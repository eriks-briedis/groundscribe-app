"""A user's projects: list, create, rename, delete.

Starting a project needs no model: it begins with the document it is given, or
with an empty page.
"""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.document_reconciler import document_reconciler
from groundscribe.api.project_access import (
    current_project_out,
    findings_out,
    owned_project,
    project_out,
    revision_log,
)
from groundscribe.api.project_schemas import CreateProjectRequest, ProjectOut, RenameProjectRequest
from groundscribe.app.runtime import Runtime
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim
from groundscribe.document import empty_document
from groundscribe.projects.content import prepare
from groundscribe.projects.library import ProjectLibrary
from groundscribe.projects.models import Project

router = APIRouter(prefix="/projects", tags=["projects"])


def _library(session: Session, runtime: Runtime) -> ProjectLibrary:
    return ProjectLibrary(session, revision_log(session, runtime), clock=runtime.clock)


@router.get("", operation_id="list_projects")
def list_projects(
    user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> list[ProjectOut]:
    """The signed-in user's projects, most recently edited first."""
    findings = ClaimLedger(session).findings(
        Claim.project_id.in_(select(Project.id).where(Project.user_id == user.id))
    )
    return [
        project_out(project, head, count, findings_out(findings.get(project.id)))
        for project, head, count in _library(session, runtime).owned_by(user)
    ]


@router.post("", operation_id="create_project", status_code=201)
def create_project(
    body: CreateProjectRequest, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> ProjectOut:
    """A new project, with ``document`` or an empty page as its first revision."""
    prepared = prepare(empty_document() if body.document is None else body.document)
    project = _library(session, runtime).create(user, title=body.title, prepared=prepared)
    document_reconciler(session)(project, prepared.document, 1, project.created_at)
    # Every claim of a new project is unchecked, so there is nothing to tally.
    return project_out(project, revision_log(session, runtime).head(project), 0, findings_out({}))


@router.patch("/{project_id}", operation_id="rename_project")
def rename_project(
    project_id: str,
    body: RenameProjectRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ProjectOut:
    """Give the project a title of its own; it no longer follows the document's."""
    project = owned_project(session, project_id, user)
    _library(session, runtime).rename(project, body.title)
    head = revision_log(session, runtime).head(project)
    return current_project_out(session, runtime, project, head)


@router.delete("/{project_id}", operation_id="delete_project", status_code=204)
def delete_project(
    project_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Delete the project and every revision of it."""
    _library(session, runtime).delete(owned_project(session, project_id, user))


__all__ = ["router"]
