"""A project's sources: add, read, replace, search, download and take tables from.

Adding a file stores it and answers at once; the text is read by a background
job, which the response names so the web app can follow it. Nothing here calls
a model.
"""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, Query, Response, UploadFile

from groundscribe.accounts.errors import InvalidInput, NotFound
from groundscribe.api.body_limit import BodyRule
from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.project_access import owned_project
from groundscribe.api.source_access import (
    download,
    newest_tables,
    read_upload,
    resting_on,
    search_hit,
    segment_out,
    source_detail,
    source_library,
    source_out,
    source_reader,
)
from groundscribe.api.source_schemas import (
    PasteSourceRequest,
    SearchHit,
    SegmentPage,
    SourceChanges,
    SourceDetail,
    SourceOut,
    SourceRowOut,
    SourceTableList,
    SourceTableOut,
    SourceTablePage,
    SourceText,
    Text,
    UpdateSourceRequest,
)
from groundscribe.sources import naming
from groundscribe.sources.changes import compare
from groundscribe.sources.enums import RevisionStatus, SourceRole
from groundscribe.sources.errors import NotReady, TooLarge
from groundscribe.sources.limits import MAX_PASTED_CHARS, MAX_UPLOAD_BYTES
from groundscribe.sources.search import search

router = APIRouter(prefix="/projects/{project_id}/sources", tags=["sources"])

Ordinal = Annotated[int, Path(ge=1, le=2**31 - 1)]
TableIndex = Annotated[int, Path(ge=0, le=2**31 - 1)]
SourceFile = Annotated[UploadFile, File()]

#: What a multipart body holds besides the file: boundaries and the other fields.
_MULTIPART_OVERHEAD = 64 * 1024

#: The longest a UTF-8 character is, so a paste of the most characters allowed fits.
_UTF8_MAX_BYTES = 4

#: The routes that take more than the general body limit.
BODY_RULES = (
    BodyRule(
        re.compile(r"/projects/[^/]+/sources(?:/[^/]+/revisions)?"),
        MAX_UPLOAD_BYTES + _MULTIPART_OVERHEAD,
        str(TooLarge()),
    ),
    BodyRule(
        re.compile(r"/projects/[^/]+/sources/text"),
        MAX_PASTED_CHARS * _UTF8_MAX_BYTES + _MULTIPART_OVERHEAD,
        f"Pasted text up to {MAX_PASTED_CHARS:,} characters can be added.",
    ),
)


@router.get("", operation_id="list_sources")
def list_sources(
    project_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> list[SourceOut]:
    """The project's sources, in the order they were added."""
    project = owned_project(session, project_id, user)
    return [
        source_out(source, current)
        for source, current in source_library(session, runtime).listing(project)
    ]


@router.post("", operation_id="upload_source", status_code=201)
def upload_source(
    project_id: str,
    file: SourceFile,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
    role: Annotated[SourceRole, Form()] = SourceRole.SOURCE,
) -> SourceOut:
    """Add a file as ``multipart/form-data``: the part ``file``, and optionally ``role``.

    The original is kept as it came. Its text is read in the background.
    """
    project = owned_project(session, project_id, user)
    name = naming.file_name(file.filename or "")
    library = source_library(session, runtime)
    source = library.add(project, name=name, file_name=name, data=read_upload(file.file), role=role)
    return source_out(source, library.current(source))


@router.post("/text", operation_id="paste_source", status_code=201)
def paste_source(
    project_id: str,
    body: PasteSourceRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> SourceOut:
    """Add pasted text, kept as a Markdown file called ``name``."""
    project = owned_project(session, project_id, user)
    library = source_library(session, runtime)
    source = library.paste(project, name=body.name, text=body.text, role=body.role)
    return source_out(source, library.current(source))


@router.get("/search", operation_id="search_sources")
def search_sources(
    project_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[SearchHit]:
    """The passages of the project's sources that best match ``q``.

    Only the current, readable revision of each source that is evidence is
    searched; an existing draft is not.
    """
    project = owned_project(session, project_id, user)
    return [search_hit(found) for found in search(session, project, q, limit=limit)]


@router.get("/{source_id}", operation_id="get_source")
def get_source(
    project_id: str,
    source_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> SourceDetail:
    """The source, all its revisions newest first, and the articles that rest on it."""
    project = owned_project(session, project_id, user)
    library = source_library(session, runtime)
    source = library.get(project, source_id)
    used_by = resting_on(session, runtime, project).get(source.id, ())
    return source_detail(source, library.current(source), library.revisions(source), used_by)


@router.patch("/{source_id}", operation_id="update_source")
def update_source(
    project_id: str,
    source_id: str,
    body: UpdateSourceRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> SourceOut:
    """Rename the source, or change whether it is evidence or an existing draft."""
    library = source_library(session, runtime)
    source = library.get(owned_project(session, project_id, user), source_id)
    library.update(source, name=body.name, role=body.role)
    return source_out(source, library.current(source))


@router.delete("/{source_id}", operation_id="delete_source", status_code=204)
def delete_source(
    project_id: str, source_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Delete the source with its revisions and segments.

    Never refused for the articles that rest on it: the claims linked to it are marked as
    needing a recheck and the tables copied from it say their source is gone. The web app
    names those articles first, from `used_by` of the source's detail.
    """
    project = owned_project(session, project_id, user)
    library = source_library(session, runtime)
    library.delete(project, library.get(project, source_id))


@router.post("/{source_id}/revisions", operation_id="replace_source", status_code=201)
def replace_source(
    project_id: str,
    source_id: str,
    file: SourceFile,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
    name: Annotated[Text | None, Form()] = None,
) -> SourceOut:
    """Add a new revision from a file and make it current. Earlier revisions are kept.

    The source keeps its name unless the form field ``name`` is given.
    """
    project = owned_project(session, project_id, user)
    library = source_library(session, runtime)
    source = library.get(project, source_id)
    library.replace(
        project,
        source,
        file_name=naming.file_name(file.filename or ""),
        data=read_upload(file.file),
        name=name,
    )
    return source_out(source, library.current(source))


@router.post("/{source_id}/retry", operation_id="retry_source")
def retry_source(
    project_id: str, source_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> SourceOut:
    """Read the current revision again. Refused with 409 unless it could not be read."""
    project = owned_project(session, project_id, user)
    library = source_library(session, runtime)
    source = library.get(project, source_id)
    library.retry(project, source)
    return source_out(source, library.current(source))


@router.get("/{source_id}/revisions/{ordinal}/segments", operation_id="list_segments")
def list_segments(
    project_id: str,
    source_id: str,
    ordinal: Ordinal,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    around: Annotated[int | None, Query(ge=0)] = None,
    before: Annotated[int | None, Query(ge=0)] = None,
) -> SegmentPage:
    """A page of the revision's segments in order.

    With ``around`` (a segment's ordinal) the page is centred on that segment
    and ``offset`` is ignored. With ``before`` (a segment's ordinal) the page is
    the ``limit`` segments just before it, in ascending order, for reading
    backwards. ``before`` is refused with ``around`` or a non-zero ``offset``.
    """
    if before is not None and (around is not None or offset):
        raise InvalidInput(
            "Ask for the segments before one, around one, or from an offset, not more than one.",
            field="before",
        )
    library = source_library(session, runtime)
    source = library.get(owned_project(session, project_id, user), source_id)
    revision = library.revision(source, ordinal)
    segments = source_reader(session, runtime).segments(
        revision, offset=offset, limit=limit, around=around, before=before
    )
    return SegmentPage(
        total=revision.segment_count, segments=[segment_out(segment) for segment in segments]
    )


@router.get("/{source_id}/revisions/{ordinal}/changes", operation_id="list_source_changes")
def list_source_changes(
    project_id: str,
    source_id: str,
    ordinal: Ordinal,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> SourceChanges:
    """Which segments of this revision are new since the one before it, by their text."""
    library = source_library(session, runtime)
    source = library.get(owned_project(session, project_id, user), source_id)
    revision = library.revision(source, ordinal)
    if revision.status is not RevisionStatus.READY:
        raise NotReady("This revision has not been read, so there is nothing to compare.")
    if ordinal == 1:
        return SourceChanges(previous_ordinal=None, added=[], removed_count=0)
    reader = source_reader(session, runtime)
    changes = compare(
        reader.text_hashes(library.revision(source, ordinal - 1)), reader.text_hashes(revision)
    )
    return SourceChanges(
        previous_ordinal=ordinal - 1, added=changes.added, removed_count=changes.removed
    )


@router.get("/{source_id}/revisions/{ordinal}/text", operation_id="get_source_text")
def get_source_text(
    project_id: str,
    source_id: str,
    ordinal: Ordinal,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> SourceText:
    """The revision's whole extracted text. Refused with 409 until it has been read."""
    library = source_library(session, runtime)
    source = library.get(owned_project(session, project_id, user), source_id)
    revision = library.revision(source, ordinal)
    return SourceText(
        text=source_reader(session, runtime).text(revision),
        locator_kind=revision.locator_kind,
        char_count=revision.char_count,
    )


@router.get("/{source_id}/tables", operation_id="list_source_tables")
def list_source_tables(
    project_id: str,
    source_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> SourceTableList:
    """The tables of the source's newest revision that was read: a CSV or TSV file is one, and
    each pipe table of a Markdown source is one. Empty for a source with none."""
    source = source_library(session, runtime).get(
        owned_project(session, project_id, user), source_id
    )
    found = newest_tables(session, runtime, source)
    return SourceTableList(
        tables=[
            SourceTableOut(
                index=table.index,
                label=table.label,
                columns=list(table.columns),
                row_count=len(table.rows),
            )
            for table in (found[1] if found else [])
        ]
    )


@router.get("/{source_id}/tables/{index}", operation_id="get_source_table")
def get_source_table(
    project_id: str,
    source_id: str,
    index: TableIndex,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> SourceTablePage:
    """A page of the rows of one table of the source's newest revision that was read."""
    source = source_library(session, runtime).get(
        owned_project(session, project_id, user), source_id
    )
    found = newest_tables(session, runtime, source)
    if found is None or index >= len(found[1]):
        raise NotFound("No such table.")
    revision, tables = found
    table = tables[index]
    return SourceTablePage(
        columns=list(table.columns),
        rows=[
            SourceRowOut(row=number, cells=list(cells))
            for number, cells in enumerate(table.rows[offset : offset + limit], start=offset + 1)
        ],
        row_count=len(table.rows),
        revision=revision,
    )


@router.get(
    "/{source_id}/revisions/{ordinal}/original",
    operation_id="download_source",
    response_class=Response,
    responses={
        200: {
            "description": "The file exactly as it was added, always as an attachment.",
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
def download_source(
    project_id: str,
    source_id: str,
    ordinal: Ordinal,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> Response:
    """The stored original, byte for byte."""
    library = source_library(session, runtime)
    source = library.get(owned_project(session, project_id, user), source_id)
    revision = library.revision(source, ordinal)
    return download(source_reader(session, runtime).original(revision), revision.file_name)


__all__ = ["BODY_RULES", "router"]
