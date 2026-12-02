"""The revision waiting for the writer's decision, and what deciding it does to the notes.

A finished revision is kept as the result of its job, so the article's text is
stored once; what is added to it is the writer's decision. A revision is *waiting*
while its job succeeded and no decision was recorded. At most one is: starting a
new run discards the one waiting first. Accepting it makes the notes it answered
``applied``; discarding it, and anything that makes it stale (a note it answers is
reworded or deleted), makes them ``pending`` again.

Bound to a session; never commits. Whoever changes a waiting revision holds the
article's row lock, as the comment routes and the job's recording do.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentScope, CommentStatus
from groundscribe.comments.models import Comment
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article
from groundscribe.revising.errors import RevisionNotWaiting

REVISE_ARTICLE = "revise_article"

#: The key of the result that records what the writer decided.
DECISION = "decision"


class RevisionDecision(StrEnum):
    """What the writer decided about a revision."""

    ACCEPTED = "accepted"
    DISCARDED = "discarded"


def revision_key(article_id: str) -> str:
    """What makes two requests the same work: one live revision per article."""
    return f"revision:{article_id}"


class WaitingRevisions:
    """The revision of an article that waits for its writer, if there is one."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def of(self, article: Article) -> Job | None:
        """The newest revision that was written and not decided.

        It is always the newest one that succeeded: a new run discards the one waiting
        before it is queued.
        """
        newest = JobQueue(self._session).last_ended(
            REVISE_ARTICLE, article.id, (JobStatus.SUCCEEDED,)
        )
        if newest is None or "markdown" not in newest.result or DECISION in newest.result:
            return None
        return newest

    def decide(
        self, article: Article, job_id: str, decision: RevisionDecision, now: datetime
    ) -> None:
        """Record the decision about the waiting revision ``job_id``.

        Raises :class:`~groundscribe.revising.errors.RevisionNotWaiting` when it is not the
        revision that is waiting.
        """
        waiting = self.of(article)
        if waiting is None or waiting.id != job_id:
            raise RevisionNotWaiting()
        self._close(article, waiting, decision, now)

    def discard(self, article: Article, now: datetime) -> None:
        """Discard the waiting revision, if there is one."""
        waiting = self.of(article)
        if waiting is not None:
            self._close(article, waiting, RevisionDecision.DISCARDED, now)

    def discard_answering(self, article: Article, comment_id: str, now: datetime) -> None:
        """Discard the waiting revision if it answers the note: it answers words that no longer
        stand."""
        waiting = self.of(article)
        if waiting is not None and comment_id in waiting.result["comment_ids"]:
            self._close(article, waiting, RevisionDecision.DISCARDED, now)

    def release_unanswered(self, article: Article, now: datetime) -> None:
        """Make ``pending`` again every note a revision is said to answer that no revision
        waiting answers.

        A run that was stopped or lost after it had recorded its answer leaves notes like
        that, and nothing else would ever let the writer ask for them again.
        """
        waiting = self.of(article)
        answered = set() if waiting is None else set(waiting.result["comment_ids"])
        for note in self._notes(article):
            if note.status is CommentStatus.PROPOSED and note.id not in answered:
                _move(note, CommentStatus.PENDING, now)

    def _close(
        self, article: Article, revision: Job, decision: RevisionDecision, now: datetime
    ) -> None:
        revision.result = {**revision.result, DECISION: decision.value}
        status = (
            CommentStatus.APPLIED
            if decision is RevisionDecision.ACCEPTED
            else CommentStatus.PENDING
        )
        answered = set(revision.result["comment_ids"])
        for note in self._notes(article):
            if note.id in answered and note.status is CommentStatus.PROPOSED:
                _move(note, status, now)

    def _notes(self, article: Article) -> list[Comment]:
        return list(
            self._session.scalars(
                select(Comment).where(
                    Comment.article_id == article.id, Comment.scope == CommentScope.ARTICLE
                )
            )
        )


def _move(note: Comment, status: CommentStatus, now: datetime) -> None:
    note.status = status
    note.error = None
    note.updated_at = now


__all__ = [
    "DECISION",
    "REVISE_ARTICLE",
    "RevisionDecision",
    "WaitingRevisions",
    "revision_key",
]
