"""Which comments an edit run covers, and asking for one.

A request names comments, or none to mean every comment that is waiting. It
becomes the payload of a ``propose_edits`` job. One run at a time per article, and
none while a review is being written: the proposals of a run are made against the text
as it was read, and a second run over the same comments would answer them twice.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.comments.enums import CommentScope, CommentStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.limits import MAX_COMMENTS_PER_RUN
from groundscribe.editing.errors import (
    ArticleNote,
    EditsRunning,
    NotFixable,
    NothingToFix,
    TooManyEditRequests,
    TooManyToFix,
)
from groundscribe.editing.limits import MAX_EDIT_REQUESTS_PER_MINUTE
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article
from groundscribe.reviewing.keys import review_key
from groundscribe.revising.errors import SomethingIsBeingWritten

PROPOSE_EDITS = "propose_edits"


def edit_key(article_id: str) -> str:
    """What makes two requests the same work: one live run per article."""
    return f"edits:{article_id}"


@dataclass(frozen=True)
class EditRequest:
    comment_ids: tuple[str, ...]

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> EditRequest:
        return cls(tuple(payload["comment_ids"]))

    def payload(self) -> dict[str, Any]:
        return {"comment_ids": list(self.comment_ids)}


def choose_comments(
    session: Session, article: Article, comment_ids: Sequence[str] | None
) -> EditRequest:
    """The request for ``comment_ids``, or for every comment that is waiting when they are ``None``.

    Takes the article's row lock, so a second request made at the same moment
    waits and then sees what the first did. Without ids at most
    ``MAX_COMMENTS_PER_RUN`` comments are taken, the oldest first; a note on the whole
    article is never one of them. Refused when a named comment is such a note, is not in
    the article or not waiting for an edit, when too many are named, and when there is
    nothing to fix.
    """
    ledger = CommentLedger(session)
    ledger.lock(article)
    live = {comment.id: comment for comment in ledger.live(article)}
    if comment_ids is None:
        chosen = [
            id_
            for id_, comment in live.items()
            if comment.scope is CommentScope.SELECTION and comment.status is CommentStatus.PENDING
        ]
        chosen = chosen[:MAX_COMMENTS_PER_RUN]
    else:
        chosen = list(dict.fromkeys(comment_ids))
        if len(chosen) > MAX_COMMENTS_PER_RUN:
            raise TooManyToFix()
        if any(id_ in live and live[id_].scope is CommentScope.ARTICLE for id_ in chosen):
            raise ArticleNote()
        if any(id_ not in live or live[id_].status is not CommentStatus.PENDING for id_ in chosen):
            raise NotFixable()
    if not chosen:
        raise NothingToFix()
    return EditRequest(tuple(chosen))


def enqueue_edits(
    session: Session, article: Article, request: EditRequest, *, user_id: str, clock: Clock
) -> Job:
    """Queue the run for the article.

    Called after :func:`choose_comments`, under the lock it took. Refused with
    :class:`EditsRunning` while a run is waiting or running, with
    :class:`~groundscribe.revising.errors.SomethingIsBeingWritten` while a review is, and with
    :class:`TooManyEditRequests` after ``MAX_EDIT_REQUESTS_PER_MINUTE`` requests
    in the last minute.
    """
    queue = JobQueue(session, clock=clock)
    if queue.active(edit_key(article.id)) is not None:
        raise EditsRunning()
    if queue.active(review_key(article.id)) is not None:
        raise SomethingIsBeingWritten()
    wait = queue.wait_for_room(PROPOSE_EDITS, article.id, limit=MAX_EDIT_REQUESTS_PER_MINUTE)
    if wait is not None:
        raise TooManyEditRequests(wait)
    return queue.enqueue(
        kind=PROPOSE_EDITS,
        payload=request.payload(),
        dedupe_key=edit_key(article.id),
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
    )


__all__ = ["PROPOSE_EDITS", "EditRequest", "choose_comments", "edit_key", "enqueue_edits"]
