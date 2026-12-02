"""A user's projects: list, create, read, rename, delete.

Starting a project needs no model: it begins with its first article, which holds the
document it is given, or an empty page.
"""

from __future__ import annotations

from fastapi import APIRouter

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.document_reconciler import document_reconciler
from groundscribe.api.project_access import (
    article_out,
    current_project_out,
    findings_out,
    owned_project,
    project_library,
    project_out,
)
from groundscribe.api.project_schemas import (
    CreatedProject,
    CreateProjectRequest,
    ProjectOut,
    RenameProjectRequest,
)
from groundscribe.document import empty_document
from groundscribe.projects.content import prepare
from groundscribe.projects.revisions import RevisionLog

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", operation_id="list_projects")
def list_projects(
    user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> list[ProjectOut]:
    """The signed-in user's projects, most recently edited first."""
    return [
        project_out(row.project, row.article_count, row.source_count)
        for row in project_library(session, runtime).owned_by(user)
    ]


@router.post("", operation_id="create_project", status_code=201)
def create_project(
    body: CreateProjectRequest, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> CreatedProject:
    """A new project with its first article, whose first revision is `document` or an empty page."""
    prepared = prepare(empty_document() if body.document is None else body.document)
    project, article = project_library(session, runtime).create(
        user, title=body.title, prepared=prepared
    )
    document_reconciler(session)(article, prepared.document, 1, article.created_at)
    head = RevisionLog(session, runtime.blobs).head(article)
    # Every claim of a new article is unchecked, so there is nothing to tally.
    return CreatedProject(
        **project_out(project, 1, 0).model_dump(),
        article=article_out(article, head, findings_out({})),
    )


@router.get("/{project_id}", operation_id="get_project")
def get_project(
    project_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> ProjectOut:
    """One of the signed-in user's projects."""
    return current_project_out(session, runtime, owned_project(session, project_id, user))


@router.patch("/{project_id}", operation_id="rename_project")
def rename_project(
    project_id: str,
    body: RenameProjectRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ProjectOut:
    """Give the project a new name. Its articles keep theirs."""
    project = owned_project(session, project_id, user)
    project_library(session, runtime).rename(project, body.title)
    return current_project_out(session, runtime, project)


@router.delete("/{project_id}", operation_id="delete_project", status_code=204)
def delete_project(
    project_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Delete the project with its articles, their revisions and its sources."""
    project_library(session, runtime).delete(owned_project(session, project_id, user))


__all__ = ["router"]
