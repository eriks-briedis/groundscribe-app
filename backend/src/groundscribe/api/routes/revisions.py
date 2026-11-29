"""A project's version history: list, read, name, compare, restore.

History is only added to. Restoring a revision appends a copy of it; nothing
is deleted or rewritten.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import Field

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.document_reconciler import document_reconciler
from groundscribe.api.project_access import (
    CONFLICT_RESPONSE,
    conflict_response,
    current_project_out,
    owned_project,
    revision_log,
    revision_out,
)
from groundscribe.api.project_schemas import (
    DiffBlock,
    DiffSegment,
    DiffSummary,
    NameRevisionRequest,
    RestoredDocument,
    RestoreRevisionRequest,
    RevisionDetail,
    RevisionDiff,
    RevisionOut,
)
from groundscribe.document.diff import diff
from groundscribe.projects.saving import Conflict, DocumentSaver

router = APIRouter(prefix="/projects/{project_id}/revisions", tags=["revisions"])

Ordinal = Annotated[int, Field(ge=1)]


@router.get("", operation_id="list_revisions")
def list_revisions(
    project_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> list[RevisionOut]:
    """Every revision of the project, newest first."""
    project = owned_project(session, project_id, user)
    return [
        revision_out(revision, project)
        for revision in revision_log(session, runtime).newest_first(project)
    ]


@router.get("/{ordinal}", operation_id="get_revision")
def get_revision(
    project_id: str, ordinal: int, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> RevisionDetail:
    """One revision with its document."""
    project = owned_project(session, project_id, user)
    log = revision_log(session, runtime)
    revision = log.get(project, ordinal)
    return RevisionDetail(
        **revision_out(revision, project).model_dump(), document=log.document(revision)
    )


@router.patch("/{ordinal}", operation_id="name_revision")
def name_revision(
    project_id: str,
    ordinal: int,
    body: NameRevisionRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> RevisionOut:
    """Name a version, or clear its name with ``null``."""
    project = owned_project(session, project_id, user)
    revision = revision_log(session, runtime).name(project, ordinal, body.name)
    return revision_out(revision, project)


@router.post(
    "/{ordinal}/restore",
    operation_id="restore_revision",
    response_model=RestoredDocument,
    responses=CONFLICT_RESPONSE,
)
def restore_revision(
    project_id: str,
    ordinal: int,
    body: RestoreRevisionRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> RestoredDocument | JSONResponse:
    """Make this revision's document current again, as a new revision.

    Refused with 409 if the document changed since ``base_etag``, so work
    saved from another tab is not replaced unseen.
    """
    project = owned_project(session, project_id, user)
    log = revision_log(session, runtime)
    saver = DocumentSaver(session, log, clock=runtime.clock, reconcile=document_reconciler(session))
    outcome = saver.restore(project, ordinal, base_etag=body.base_etag, force=body.force)
    if isinstance(outcome, Conflict):
        return conflict_response(outcome, project)
    return RestoredDocument(
        etag=outcome.etag,
        revision=revision_out(outcome.revision, project),
        document=log.document(outcome.revision),
        project=current_project_out(session, runtime, project, outcome.revision),
    )


@router.get("/{ordinal}/diff", operation_id="diff_revision")
def diff_revision(
    project_id: str,
    ordinal: int,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    against: Annotated[Literal["head"] | Ordinal, Query()] = "head",
) -> RevisionDiff:
    """What changed from this revision to ``against``: another ordinal, or the head."""
    project = owned_project(session, project_id, user)
    log = revision_log(session, runtime)
    revision = log.get(project, ordinal)
    other = log.head(project) if against == "head" else log.get(project, against)
    found = diff(log.document(revision), log.document(other))
    return RevisionDiff(
        revision=revision_out(revision, project),
        against=revision_out(other, project),
        granularity=found.granularity,
        identical=found.identical,
        only_formatting=found.only_formatting,
        summary=DiffSummary(words_added=found.words_added, words_removed=found.words_removed),
        blocks=[
            DiffBlock(
                change=block.change,
                block_type=block.block_type,
                block_id=block.block_id,
                level=block.level,
                depth=block.depth,
                format_changed=block.format_changed,
                coarse=block.coarse,
                segments=[
                    DiffSegment(op=segment.op, text=segment.text) for segment in block.segments
                ],
            )
            for block in found.blocks
        ],
    )


__all__ = ["router"]
