"""The tools: what a program can ask of the server.

Each is a thin wrapper. It finds who the key acts for, does the work in a thread
through the runtime's transactions as a route would, and answers with the typed
result of the domain code that did it.
"""

from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import NotFound
from groundscribe.api.document_reconciler import document_reconciler
from groundscribe.api.source_access import source_library, source_reader
from groundscribe.app.runtime import Runtime, RuntimeFactory
from groundscribe.document import empty_document
from groundscribe.importing.commits import ImportCommits
from groundscribe.importing.limits import MAX_ITEMS
from groundscribe.importing.previews import ImportPreviews
from groundscribe.importing.schemas import ImportPreview, ImportResult, SourceInput
from groundscribe.importing.staging import Staging
from groundscribe.mcp_server import descriptions
from groundscribe.mcp_server.access import (
    UNKNOWN_SOURCE,
    caller,
    owned_project,
    run,
    source_of,
)
from groundscribe.mcp_server.schemas import (
    CreatedProject,
    ProjectEntry,
    ProjectList,
    SourceContent,
    SourceList,
)
from groundscribe.mcp_server.views import source_content, source_entry
from groundscribe.projects.content import prepare
from groundscribe.projects.library import MAX_TITLE_LENGTH, ProjectLibrary
from groundscribe.projects.revisions import RevisionLog
from groundscribe.sources.enums import RevisionStatus, SourceRole

#: The most characters of text one call to get_source returns.
MAX_TEXT_LIMIT = 50_000
DEFAULT_TEXT_LIMIT = 20_000


def _hints(*, reads: bool, repeatable: bool) -> ToolAnnotations:
    """What a client may assume of a tool: it never deletes, and it talks to this server only."""
    return ToolAnnotations(
        read_only_hint=reads,
        destructive_hint=False,
        idempotent_hint=repeatable,
        open_world_hint=False,
    )


_READS = _hints(reads=True, repeatable=True)

ProjectId = Annotated[str, Field(description="The project's id, from list_projects.")]


def register_tools(server: MCPServer, runtime_factory: RuntimeFactory) -> None:
    """Add every tool to ``server``; each gets its runtime from ``runtime_factory`` when called."""

    @server.tool(
        name="list_projects",
        title="List projects",
        description=descriptions.LIST_PROJECTS,
        annotations=_READS,
    )
    async def list_projects(ctx: Context) -> ProjectList:
        user, runtime = caller(ctx), runtime_factory()

        def work() -> ProjectList:
            with runtime.read_transaction() as session:
                owned = _projects(session, runtime).owned_by(user)
                return ProjectList(
                    projects=[
                        ProjectEntry(
                            id=project.id,
                            title=project.title,
                            updated_at=project.updated_at,
                            source_count=count,
                        )
                        for project, _head, count in owned
                    ]
                )

        return await run(work)

    @server.tool(
        name="create_project",
        title="Create a project",
        description=descriptions.CREATE_PROJECT,
        annotations=_hints(reads=False, repeatable=False),
    )
    async def create_project(
        ctx: Context,
        title: Annotated[
            str,
            Field(description=f"The article's working title, 1 to {MAX_TITLE_LENGTH} characters."),
        ],
    ) -> CreatedProject:
        user, runtime = caller(ctx), runtime_factory()

        def work() -> CreatedProject:
            with runtime.transaction() as session:
                prepared = prepare(empty_document())
                project = _projects(session, runtime).create(user, title=title, prepared=prepared)
                document_reconciler(session)(project, prepared.document, 1, project.created_at)
                return CreatedProject(id=project.id, title=project.title)

        return await run(work)

    @server.tool(
        name="list_sources",
        title="List a project's sources",
        description=descriptions.LIST_SOURCES,
        annotations=_READS,
    )
    async def list_sources(ctx: Context, project_id: ProjectId) -> SourceList:
        user, runtime = caller(ctx), runtime_factory()

        def work() -> SourceList:
            with runtime.read_transaction() as session:
                project = owned_project(session, project_id, user)
                listing = source_library(session, runtime).listing(project)
                return SourceList(
                    sources=[
                        source_entry(source, revision)
                        for source, revision in listing
                        if source.role is SourceRole.SOURCE
                    ]
                )

        return await run(work)

    @server.tool(
        name="get_source",
        title="Read a source",
        description=descriptions.GET_SOURCE,
        annotations=_READS,
    )
    async def get_source(
        ctx: Context,
        project_id: ProjectId,
        source_id: Annotated[str, Field(description="The source's id, from list_sources.")],
        offset: Annotated[
            int, Field(ge=0, description="Where in the extracted text to start, in characters.")
        ] = 0,
        limit: Annotated[
            int,
            Field(ge=1, le=MAX_TEXT_LIMIT, description="At most this many characters."),
        ] = DEFAULT_TEXT_LIMIT,
    ) -> SourceContent:
        user, runtime = caller(ctx), runtime_factory()

        def work() -> SourceContent:
            with runtime.read_transaction() as session:
                project = owned_project(session, project_id, user)
                library = source_library(session, runtime)
                source = source_of(library, project, source_id)
                if source.role is not SourceRole.SOURCE:
                    raise NotFound(UNKNOWN_SOURCE)
                revision = library.current(source)
                reader = source_reader(session, runtime)
                text = reader.text(revision) if revision.status is RevisionStatus.READY else ""
                return source_content(source, revision, text=text, offset=offset, limit=limit)

        return await run(work)

    @server.tool(
        name="preview_source_import",
        title="Preview a source import",
        description=descriptions.PREVIEW,
        # Nothing is added to the project, so it reads; but each call stages a batch and gives
        # a new import_id, so repeating it is not the same as doing it once.
        annotations=_hints(reads=True, repeatable=False),
    )
    async def preview_source_import(
        ctx: Context,
        project_id: ProjectId,
        sources: Annotated[
            list[SourceInput],
            Field(
                min_length=1,
                max_length=MAX_ITEMS,
                description=f"The sources to import, 1 to {MAX_ITEMS}.",
            ),
        ],
    ) -> ImportPreview:
        user, runtime = caller(ctx), runtime_factory()

        def work() -> ImportPreview:
            with runtime.transaction() as session:
                project = owned_project(session, project_id, user)
                return _previews(session, runtime).preview(user, project, sources)

        return await run(work)

    @server.tool(
        name="commit_source_import",
        title="Commit a source import",
        description=descriptions.COMMIT,
        annotations=_hints(reads=False, repeatable=True),
    )
    async def commit_source_import(
        ctx: Context,
        import_id: Annotated[
            str, Field(description="The import_id that preview_source_import answered.")
        ],
    ) -> ImportResult:
        user, runtime = caller(ctx), runtime_factory()

        def work() -> ImportResult:
            with runtime.transaction() as session:
                return _commits(session, runtime).commit(user, import_id)

        return await run(work)


def _projects(session: Session, runtime: Runtime) -> ProjectLibrary:
    return ProjectLibrary(session, RevisionLog(session, runtime.blobs), clock=runtime.clock)


def _previews(session: Session, runtime: Runtime) -> ImportPreviews:
    staging = Staging(session, runtime.blobs, clock=runtime.clock)
    return ImportPreviews(session, staging, source_library(session, runtime), clock=runtime.clock)


def _commits(session: Session, runtime: Runtime) -> ImportCommits:
    staging = Staging(session, runtime.blobs, clock=runtime.clock)
    return ImportCommits(session, staging, source_library(session, runtime), clock=runtime.clock)


__all__ = ["DEFAULT_TEXT_LIMIT", "MAX_TEXT_LIMIT", "register_tools"]
