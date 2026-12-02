"""Storing a finished review, as the article's latest round.

A review is written minutes after the article was read, so it is recorded under the article's
lock and only while the run is still wanted: a review that was stopped while the model wrote
must not touch the reviews the writer is going through. Recording it numbers it after the
article's last round and deletes the rounds beyond the newest ``MAX_KEPT_ROUNDS`` with their
notes; one the writer started over deletes every earlier round, and is round 1.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article
from groundscribe.reviewing.enums import NoteStatus
from groundscribe.reviewing.limits import MAX_KEPT_ROUNDS
from groundscribe.reviewing.models import Review, ReviewNote
from groundscribe.reviewing.snapshot import Snapshot
from groundscribe.reviewing.verify import Verified


def record(
    session: Session,
    snapshot: Snapshot,
    *,
    job_id: str,
    review: Verified,
    brief: str | None,
    fresh: bool = False,
    now: datetime,
) -> dict[str, Any] | None:
    """Keep the review as the article's latest round, and give the job's result.

    ``None`` when there is nothing to record it for: the article is gone, or the run was
    stopped while the model wrote.
    """
    article = session.get(Article, snapshot.article_id)
    if article is None:
        return None
    lock_article(session, article)
    job = session.get(Job, job_id, populate_existing=True)
    if job is None or job.status is not JobStatus.RUNNING:
        return None
    last = session.scalar(select(func.max(Review.round)).where(Review.article_id == article.id))
    number = 1 if fresh or last is None else last + 1
    # A round is gone when it is older than the newest MAX_KEPT_ROUNDS, this one included.
    oldest_kept = number - MAX_KEPT_ROUNDS + 1
    forgotten: ColumnElement[bool] = Review.article_id == article.id
    if not fresh:
        forgotten = forgotten & (Review.round < oldest_kept)
    session.execute(
        delete(ReviewNote).where(ReviewNote.review_id.in_(select(Review.id).where(forgotten)))
    )
    session.execute(delete(Review).where(forgotten))
    kept = Review(
        id=uuid.uuid4().hex,
        article_id=article.id,
        job_id=job_id,
        round=number,
        verdict=review.verdict,
        summary=review.summary,
        brief=brief,
        revision_ordinal=snapshot.revision_ordinal,
        created_at=now,
    )
    session.add(kept)
    session.flush()
    session.add_all(
        ReviewNote(
            id=uuid.uuid4().hex,
            review_id=kept.id,
            article_id=article.id,
            position=position,
            kind=note.kind,
            weight=note.weight,
            body=note.body,
            scope=note.scope,
            quote=note.quote,
            target=None if note.target is None else dict(note.target),
            status=NoteStatus.OPEN,
        )
        for position, note in enumerate(review.notes)
    )
    return {
        "review_id": kept.id,
        "round": number,
        "verdict": review.verdict.value,
        "notes": len(review.notes),
        "unplaced": review.unplaced,
        "dropped": review.dropped,
        "repeated": review.repeated,
        "revision_ordinal": snapshot.revision_ordinal,
    }


__all__ = ["record"]
