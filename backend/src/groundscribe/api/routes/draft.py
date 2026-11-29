"""A project's draft: ask for one, read where drafting stands, stop one.

The model writes the draft in a background job and the job returns Markdown.
Nothing here, and nothing in the job, changes the article: the web app turns the
Markdown into the editor's own content and inserts it.
"""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.draft_schemas import DraftRequest, DraftStarted, DraftState, LastDraft
from groundscribe.api.project_access import owned_project
from groundscribe.connections.store import ConnectionStore
from groundscribe.drafting.brief import DRAFT_ARTICLE, Brief, draft_key, enqueue_draft
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

router = APIRouter(prefix="/projects/{project_id}/draft", tags=["draft"])


@router.post("", operation_id="start_draft", status_code=202)
def start_draft(
    project_id: str,
    body: DraftRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> DraftStarted:
    """Ask for a first draft of the article, written by the saved model.

    Answers 202 with the job to follow. Refused with 409 when there is no saved
    model connection, with 422 when the request says nothing and no source has
    text (`pointers`) or names a source that is not the project's
    (`source_ids`), and with 429 after five requests in a minute. A draft
    already waiting or running is not replaced, and its job is the one
    returned. Nothing is sent to the model until the job runs.
    """
    project = owned_project(session, project_id, user)
    ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).required(user.id)
    brief = Brief(
        pointers=body.pointers,
        notes=body.notes,
        reader=body.reader,
        length=body.length,
        voice=body.voice,
        source_ids=None if body.source_ids is None else tuple(dict.fromkeys(body.source_ids)),
    )
    job = enqueue_draft(session, project, brief, clock=runtime.clock)
    return DraftStarted(job_id=job.id)


@router.get("", operation_id="get_draft")
def get_draft(project_id: str, user: CurrentUser, session: ReadSessionDep) -> DraftState:
    """The draft that is waiting or running, and the last one that ended.

    That is the newest draft that succeeded or failed; one that was cancelled or
    replaced does not count.
    """
    return _state(session, owned_project(session, project_id, user))


@router.delete("", operation_id="cancel_draft", status_code=204)
def cancel_draft(project_id: str, user: CurrentUser, session: SessionDep) -> None:
    """Stop the draft that is waiting or running. Answers 204 when there is none, too."""
    project = owned_project(session, project_id, user)
    queue = JobQueue(session)
    live = queue.active(draft_key(project.id))
    if live is not None:
        queue.cancel(live)


def _state(session: Session, project: Project) -> DraftState:
    live = JobQueue(session).active(draft_key(project.id))
    ended = session.scalars(
        select(Job)
        .where(
            Job.kind == DRAFT_ARTICLE,
            Job.project_id == project.id,
            Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
        )
        .order_by(Job.completed_at.desc(), Job.id)
        .limit(1)
    ).first()
    return DraftState(
        running_job_id=None if live is None else live.id,
        last=None if ended is None else _last(ended),
    )


def _last(job: Job) -> LastDraft:
    failed = job.status is JobStatus.FAILED
    return LastDraft(
        job_id=job.id,
        finished_at=job.completed_at or job.created_at,
        brief=DraftRequest.model_validate(job.payload),
        error=job.error_message if failed else None,
        markdown=job.result.get("markdown"),
        words=job.result.get("words", 0),
        sources_used=job.result.get("sources_used", 0),
        sources_cut=job.result.get("sources_cut", False),
    )


__all__ = ["router"]
