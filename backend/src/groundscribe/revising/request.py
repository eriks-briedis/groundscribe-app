"""Which notes a revision answers, and asking for one.

A request names notes on the whole article, or none to mean every note that is
waiting. It becomes the payload of a ``revise_article`` job. One revision at a
time per article, and none while a draft, a run of edits or a review is being written: each
of them is made against the text as it was read.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.comments.enums import CommentScope, CommentStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.models import Comment
from groundscribe.drafting.brief import draft_key
from groundscribe.editing.request import edit_key
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article
from groundscribe.reviewing.keys import review_key
from groundscribe.revising.errors import (
    NoNotes,
    NotRevisable,
    SomethingIsBeingWritten,
    TooManyNotes,
    TooManyRevisions,
)
from groundscribe.revising.limits import (
    MAX_NOTES_CHARS,
    MAX_NOTES_PER_REVISION,
    MAX_REVISIONS_PER_MINUTE,
)
from groundscribe.revising.waiting import REVISE_ARTICLE, WaitingRevisions, revision_key


@dataclass(frozen=True)
class RevisionRequest:
    comment_ids: tuple[str, ...]

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> RevisionRequest:
        return cls(tuple(payload["comment_ids"]))

    def payload(self) -> dict[str, Any]:
        return {"comment_ids": list(self.comment_ids)}


def choose_notes(
    session: Session, article: Article, comment_ids: Sequence[str] | None, now: datetime
) -> RevisionRequest:
    """The request for ``comment_ids``, or for every note that is waiting when they are ``None``.

    Takes the article's row lock, so a second request made at the same moment waits and
    then sees what the first did. Refused with :class:`SomethingIsBeingWritten` while
    a revision, a draft, a run of edits or a review is waiting or running. A revision that was
    finished and not decided is discarded first, its notes waiting again, so that the new
    revision may answer them. Without ids the oldest notes are taken up to what one
    revision can answer. Refused when a named note is not a note on the whole article that
    is waiting, when too many are named, and when there is none to revise.
    """
    ledger = CommentLedger(session)
    ledger.lock(article)
    queue = JobQueue(session)
    if any(
        queue.active(key) is not None
        for key in (
            revision_key(article.id),
            draft_key(article.id),
            edit_key(article.id),
            review_key(article.id),
        )
    ):
        raise SomethingIsBeingWritten()
    revisions = WaitingRevisions(session)
    revisions.discard(article, now)
    revisions.release_unanswered(article, now)
    waiting = {
        comment.id: comment
        for comment in ledger.live(article)
        if comment.scope is CommentScope.ARTICLE and comment.status is CommentStatus.PENDING
    }
    if comment_ids is None:
        chosen = _within_the_limits(list(waiting.values()))
    else:
        chosen = [waiting[id_] for id_ in dict.fromkeys(comment_ids) if id_ in waiting]
        if len(chosen) != len(dict.fromkeys(comment_ids)):
            raise NotRevisable()
        if _within_the_limits(chosen) != chosen:
            raise TooManyNotes()
    if not chosen:
        raise NoNotes()
    return RevisionRequest(tuple(comment.id for comment in chosen))


def _within_the_limits(notes: list[Comment]) -> list[Comment]:
    """The first of the notes that one revision can answer: at most ``MAX_NOTES_PER_REVISION``,
    and ``MAX_NOTES_CHARS`` characters together."""
    taken: list[Comment] = []
    chars = 0
    for note in notes[:MAX_NOTES_PER_REVISION]:
        if chars + len(note.body) > MAX_NOTES_CHARS:
            break
        taken.append(note)
        chars += len(note.body)
    return taken


def enqueue_revision(
    session: Session, article: Article, request: RevisionRequest, *, user_id: str, clock: Clock
) -> Job:
    """Queue the revision for the article.

    Called after :func:`choose_notes`, under the lock it took. Refused with
    :class:`TooManyRevisions` after ``MAX_REVISIONS_PER_MINUTE`` requests in the last minute.
    """
    queue = JobQueue(session, clock=clock)
    wait = queue.wait_for_room(REVISE_ARTICLE, article.id, limit=MAX_REVISIONS_PER_MINUTE)
    if wait is not None:
        raise TooManyRevisions(wait)
    return queue.enqueue(
        kind=REVISE_ARTICLE,
        payload=request.payload(),
        dedupe_key=revision_key(article.id),
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
    )


__all__ = ["RevisionRequest", "choose_notes", "enqueue_revision"]
