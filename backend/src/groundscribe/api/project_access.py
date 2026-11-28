"""What the project routes share: loading a project for its owner, and its shapes.

Every route under ``/projects/{project_id}`` starts with :func:`owned_project`,
so a project that belongs to somebody else is not found, whatever is asked of
it.
"""

from __future__ import annotations

from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from groundscribe.accounts.models import User
from groundscribe.accounts.ownership import load_owned
from groundscribe.api.project_schemas import ProjectOut, RevisionOut, SaveConflict
from groundscribe.app.runtime import Runtime
from groundscribe.projects.library import ProjectLibrary
from groundscribe.projects.models import Project, Revision
from groundscribe.projects.revisions import RevisionLog
from groundscribe.projects.saving import Conflict

CONFLICT_DETAIL = (
    "This document was changed somewhere else since you opened it. Nothing was overwritten."
)

#: How a refused save is described in the contract.
CONFLICT_RESPONSE: dict[int | str, dict[str, object]] = {
    409: {"model": SaveConflict, "description": "The document changed since `base_etag`."}
}


def owned_project(session: Session, project_id: str, user: User) -> Project:
    return load_owned(session, Project, project_id, owner=user, what="project")


def revision_log(session: Session, runtime: Runtime) -> RevisionLog:
    return RevisionLog(session, runtime.blobs)


def project_out(project: Project, head: Revision, source_count: int) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        title=project.title,
        title_is_custom=project.title_is_custom,
        created_at=project.created_at,
        updated_at=project.updated_at,
        revision_ordinal=head.ordinal,
        word_count=head.word_count,
        source_count=source_count,
    )


def current_project_out(
    session: Session, runtime: Runtime, project: Project, head: Revision
) -> ProjectOut:
    """The project as it stands now, with its sources counted."""
    sources = ProjectLibrary(session, revision_log(session, runtime), clock=runtime.clock)
    return project_out(project, head, sources.source_count(project))


def revision_out(revision: Revision, project: Project) -> RevisionOut:
    return RevisionOut(
        ordinal=revision.ordinal,
        kind=revision.kind,
        name=revision.name,
        summary=revision.summary,
        word_count=revision.word_count,
        created_at=revision.created_at,
        updated_at=revision.updated_at,
        is_head=revision.id == project.head_revision_id,
    )


def conflict_response(conflict: Conflict, project: Project) -> JSONResponse:
    """409 with the current state, so the client can offer to reload or to keep its own."""
    body = SaveConflict(
        detail=CONFLICT_DETAIL,
        current_etag=conflict.current_etag,
        current_revision=revision_out(conflict.current_revision, project),
    )
    return JSONResponse(status_code=409, content=body.model_dump(mode="json"))


__all__ = [
    "CONFLICT_DETAIL",
    "CONFLICT_RESPONSE",
    "conflict_response",
    "current_project_out",
    "owned_project",
    "project_out",
    "revision_log",
    "revision_out",
]
