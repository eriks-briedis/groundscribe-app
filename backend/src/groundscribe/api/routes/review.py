"""A project's editorial review: ask for one, read where it stands, stop it, decide its notes.

The model reads the saved article, and nothing of the claim check, in a background job and
writes a verdict, a summary and notes. Nothing here, and nothing in the job, changes the
article or writes an edit: the web app makes a comment of a note the writer accepts, through
the comment routes, and tells the server which one.
"""

from __future__ import annotations

from fastapi import APIRouter

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.project_access import owned_project, revision_log
from groundscribe.api.review_access import note_out, review_state
from groundscribe.api.review_schemas import (
    NoteDecisionRequest,
    ReviewNoteOut,
    ReviewStarted,
    ReviewState,
    StartReviewRequest,
)
from groundscribe.connections.store import ConnectionStore
from groundscribe.jobs.queue import JobQueue
from groundscribe.reviewing.errors import NothingToReview
from groundscribe.reviewing.ledger import ReviewLedger
from groundscribe.reviewing.request import enqueue_review, review_key

router = APIRouter(prefix="/projects/{project_id}/review", tags=["review"])


@router.post("", operation_id="start_review", status_code=202)
def start_review(
    project_id: str,
    body: StartReviewRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ReviewStarted:
    """Ask the saved model to review the saved article, as its editor.

    Answers 202 with the job to follow. A given `brief` is the writer's line for the editor:
    it is kept for the next review, and an empty one clears it; left out or `null`, the kept
    line is used. The editor is told what it found in the last rounds and what the writer did
    about it; with `fresh: true` it is not, and this review replaces the earlier rounds as round 1
    once it is made (a review that fails leaves them as they were). Refused with 422 when the
    article has no text, and when the line is over 500 characters (`brief`); with 409 when there
    is no saved model connection (`field: connection`), when a review is waiting or running, and
    when a draft, a revision or a run of edits is; and with 429 after five requests in a minute.
    Nothing is sent to the model until the job runs.
    """
    project = owned_project(session, project_id, user)
    if revision_log(session, runtime).head(project).word_count == 0:
        raise NothingToReview()
    ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).required(user.id)
    job = enqueue_review(session, project, body.brief, fresh=body.fresh, clock=runtime.clock)
    return ReviewStarted(job_id=job.id)


@router.get("", operation_id="get_review")
def get_review(
    project_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> ReviewState:
    """The writer's line for the editor, the review that is waiting or running, and the latest
    review that finished with its notes."""
    project = owned_project(session, project_id, user)
    return review_state(session, revision_log(session, runtime), project)


@router.delete("", operation_id="cancel_review", status_code=204)
def cancel_review(project_id: str, user: CurrentUser, session: SessionDep) -> None:
    """Stop the review that is waiting or running; nothing is kept of it, and the review the
    project already has stays. Answers 204 when there is none, too."""
    project = owned_project(session, project_id, user)
    ReviewLedger(session).lock(project)
    queue = JobQueue(session)
    live = queue.active(review_key(project.id))
    if live is not None:
        queue.cancel(live)


@router.post("/notes/{note_id}/decision", operation_id="decide_review_note")
def decide_note(
    project_id: str,
    note_id: str,
    body: NoteDecisionRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ReviewNoteOut:
    """Record what the writer did with a note, and answer with the note.

    `accepted` and `discarded` are for an open note (409 "This note has been decided already.").
    `accepted` names the comment the note became, which must be one of the project's (422,
    `comment_id`), and no other decision names one. `reopened` puts a decided note back to open
    and forgets its comment (409 "Only a note that was decided can be reopened."). The comment
    is neither made nor removed here.
    """
    project = owned_project(session, project_id, user)
    ledger = ReviewLedger(session)
    ledger.lock(project)
    note = ledger.note(project, note_id)
    ledger.decide(project, note, body.decision, body.comment_id, runtime.clock())
    return note_out(note)


__all__ = ["router"]
