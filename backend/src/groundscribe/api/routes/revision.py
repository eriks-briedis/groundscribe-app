"""An article's revision of the whole article: ask for one, read where it stands, stop it, decide.

The model writes the revision in a background job, to answer the notes on the whole
article, and the job returns Markdown. Nothing here, and nothing in the job, changes the
article: the web app compares the Markdown with the saved text and replaces the article
only when the writer accepts the revision, all of it or none.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from sqlalchemy.orm import Session

from groundscribe.api.comment_access import comment_list
from groundscribe.api.comment_schemas import CommentList
from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.job_failures import failure_for_the_writer
from groundscribe.api.project_access import owned_article
from groundscribe.api.revision_schemas import (
    ArticleRevisionDecisionRequest,
    ArticleRevisionOut,
    ArticleRevisionStarted,
    ArticleRevisionState,
    LastRevisionRun,
    StartArticleRevisionRequest,
)
from groundscribe.comments.ledger import CommentLedger
from groundscribe.connections.store import ConnectionStore
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article
from groundscribe.projects.revisions import RevisionLog
from groundscribe.revising.errors import NothingToRevise
from groundscribe.revising.request import choose_notes, enqueue_revision
from groundscribe.revising.waiting import REVISE_ARTICLE, WaitingRevisions, revision_key

router = APIRouter(
    prefix="/projects/{project_id}/articles/{article_id}/revision", tags=["revision"]
)

#: The ways a revision ends that are shown.
_ENDED: dict[JobStatus, Literal["succeeded", "failed", "cancelled"]] = {
    JobStatus.SUCCEEDED: "succeeded",
    JobStatus.FAILED: "failed",
    JobStatus.CANCELLED: "cancelled",
}


@router.post("", operation_id="start_article_revision", status_code=202)
def start_revision(
    project_id: str,
    article_id: str,
    body: StartArticleRevisionRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ArticleRevisionStarted:
    """Ask the saved model to revise the whole article to answer the notes on it.

    Answers 202 with the job to follow. Without `comment_ids` the revision answers every
    note on the whole article that is waiting; named ones must be such notes
    (422, `comment_ids`). Refused with 422 when there is no such note and when the article
    has no text, with 409 when there is no saved model connection (`field: connection`)
    and when a revision, a draft or a run of edits is waiting or running, and with 429
    after five requests in a minute. A finished revision that is still waiting for the
    writer is discarded first, its notes waiting again. Nothing is sent to the model until
    the job runs.
    """
    article = owned_article(session, project_id, article_id, user)
    request = choose_notes(session, article, body.comment_ids, runtime.clock())
    if RevisionLog(session, runtime.blobs).head(article).word_count == 0:
        raise NothingToRevise()
    ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).required(user.id)
    job = enqueue_revision(session, article, request, user_id=user.id, clock=runtime.clock)
    return ArticleRevisionStarted(job_id=job.id)


@router.get("", operation_id="get_article_revision")
def get_revision(
    project_id: str, article_id: str, user: CurrentUser, session: ReadSessionDep
) -> ArticleRevisionState:
    """The revision that is waiting or running, the one that is finished and not decided, and
    how the last one that ended went."""
    return _state(session, owned_article(session, project_id, article_id, user))


@router.delete("", operation_id="cancel_article_revision", status_code=204)
def cancel_revision(
    project_id: str, article_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Stop the revision that is waiting or running; nothing is kept of it. Answers 204 when
    there is none, too. A finished revision that waits for the writer is not touched."""
    article = owned_article(session, project_id, article_id, user)
    CommentLedger(session).lock(article)
    queue = JobQueue(session)
    live = queue.active(revision_key(article.id))
    if live is not None:
        queue.cancel(live)
        WaitingRevisions(session).release_unanswered(article, runtime.clock())


@router.post("/decision", operation_id="decide_article_revision")
def decide_revision(
    project_id: str,
    article_id: str,
    body: ArticleRevisionDecisionRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> CommentList:
    """Record that the writer used the revision (`accepted`) or did not (`discarded`), and
    answer as the comment list does.

    The notes it answers become `applied` or wait again. Refused with 409 when `job_id` is not
    the revision that is waiting. The article itself is changed by the web app, not here.
    """
    article = owned_article(session, project_id, article_id, user)
    CommentLedger(session).lock(article)
    WaitingRevisions(session).decide(article, body.job_id, body.decision, runtime.clock())
    return comment_list(session, article)


def _state(session: Session, article: Article) -> ArticleRevisionState:
    queue = JobQueue(session)
    live = queue.active(revision_key(article.id))
    waiting = WaitingRevisions(session).of(article)
    ended = queue.last_ended(REVISE_ARTICLE, article.id, _ENDED)
    return ArticleRevisionState(
        running_job_id=None if live is None else live.id,
        waiting=None if waiting is None else _waiting(waiting),
        last=None if ended is None else _last(ended),
    )


def _waiting(job: Job) -> ArticleRevisionOut:
    return ArticleRevisionOut(
        job_id=job.id,
        comment_ids=job.result["comment_ids"],
        markdown=job.result["markdown"],
        words=job.result["words"],
        note=job.result["note"],
        unverified_figures=job.result["unverified_figures"],
        revision_ordinal=job.result["revision_ordinal"],
        sources_used=job.result["sources_used"],
        sources_cut=job.result["sources_cut"],
        finished_at=job.completed_at or job.created_at,
    )


def _last(job: Job) -> LastRevisionRun:
    return LastRevisionRun(
        job_id=job.id,
        status=_ENDED[job.status],
        finished_at=job.completed_at or job.created_at,
        error=failure_for_the_writer(job),
    )


__all__ = ["router"]
