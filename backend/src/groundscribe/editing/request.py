"""Which comments an edit run covers, and asking for one.

A request names comments, or none to mean every comment that is waiting. It
becomes the payload of a ``propose_edits`` job. One run at a time per article:
the proposals of a run are made against the text as it was read, and a second
run over the same comments would answer them twice.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.comments.enums import CommentStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.limits import MAX_COMMENTS_PER_RUN
from groundscribe.editing.errors import (
    EditsRunning,
    NotFixable,
    NothingToFix,
    TooManyEditRequests,
    TooManyToFix,
)
from groundscribe.editing.limits import MAX_EDIT_REQUESTS_PER_MINUTE
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

PROPOSE_EDITS = "propose_edits"

_WINDOW = timedelta(minutes=1)


def edit_key(project_id: str) -> str:
    """What makes two requests the same work: one live run per project."""
    return f"edits:{project_id}"


@dataclass(frozen=True)
class EditRequest:
    comment_ids: tuple[str, ...]

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> EditRequest:
        return cls(tuple(payload["comment_ids"]))

    def payload(self) -> dict[str, Any]:
        return {"comment_ids": list(self.comment_ids)}


def choose_comments(
    session: Session, project: Project, comment_ids: Sequence[str] | None
) -> EditRequest:
    """The request for ``comment_ids``, or for every comment that is waiting when they are ``None``.

    Takes the project's row lock, so a second request made at the same moment
    waits and then sees what the first did. Without ids at most
    ``MAX_COMMENTS_PER_RUN`` comments are taken, the oldest first. Refused when a
    named comment is not in the article or not waiting for an edit, when too many
    are named, and when there is nothing to fix.
    """
    ledger = CommentLedger(session)
    ledger.lock(project)
    live = {comment.id: comment for comment in ledger.live(project)}
    if comment_ids is None:
        chosen = [id_ for id_, comment in live.items() if comment.status is CommentStatus.PENDING]
        chosen = chosen[:MAX_COMMENTS_PER_RUN]
    else:
        chosen = list(dict.fromkeys(comment_ids))
        if len(chosen) > MAX_COMMENTS_PER_RUN:
            raise TooManyToFix()
        if any(id_ not in live or live[id_].status is not CommentStatus.PENDING for id_ in chosen):
            raise NotFixable()
    if not chosen:
        raise NothingToFix()
    return EditRequest(tuple(chosen))


def enqueue_edits(session: Session, project: Project, request: EditRequest, *, clock: Clock) -> Job:
    """Queue the run for the project.

    Called after :func:`choose_comments`, under the lock it took. Refused with
    :class:`EditsRunning` while a run is waiting or running, and with
    :class:`TooManyEditRequests` after ``MAX_EDIT_REQUESTS_PER_MINUTE`` requests
    in the last minute.
    """
    queue = JobQueue(session, clock=clock)
    if queue.active(edit_key(project.id)) is not None:
        raise EditsRunning()
    now = clock()
    recent = list(
        session.scalars(
            select(Job.created_at)
            .where(
                Job.kind == PROPOSE_EDITS,
                Job.project_id == project.id,
                Job.created_at > now - _WINDOW,
            )
            .order_by(Job.created_at)
        )
    )
    if len(recent) >= MAX_EDIT_REQUESTS_PER_MINUTE:
        raise TooManyEditRequests(recent[0] + _WINDOW - now)
    return queue.enqueue(
        kind=PROPOSE_EDITS,
        payload=request.payload(),
        dedupe_key=edit_key(project.id),
        user_id=project.user_id,
        project_id=project.id,
    )


__all__ = ["PROPOSE_EDITS", "EditRequest", "choose_comments", "edit_key", "enqueue_edits"]
