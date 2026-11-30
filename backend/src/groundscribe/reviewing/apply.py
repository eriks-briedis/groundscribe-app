"""Storing a finished review, as the project's latest.

A review is written minutes after the article was read, so it is recorded under the project's
lock and only while the run is still wanted: a review that was stopped while the model wrote
must not replace the one the writer is going through. Recording it deletes the reviews the
project had, with their notes, so that a project keeps the latest one only.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from groundscribe.db import lock_row
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.projects.models import Project
from groundscribe.reviewing.enums import NoteStatus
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
    now: datetime,
) -> dict[str, Any] | None:
    """Keep the review as the project's only one, and give the job's result.

    ``None`` when there is nothing to record it for: the project is gone, or the run was
    stopped while the model wrote.
    """
    project = session.get(Project, snapshot.project_id)
    if project is None:
        return None
    lock_row(session, project)
    job = session.get(Job, job_id, populate_existing=True)
    if job is None or job.status is not JobStatus.RUNNING:
        return None
    session.execute(delete(ReviewNote).where(ReviewNote.project_id == project.id))
    session.execute(delete(Review).where(Review.project_id == project.id))
    kept = Review(
        id=uuid.uuid4().hex,
        project_id=project.id,
        job_id=job_id,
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
            project_id=project.id,
            position=position,
            kind=note.kind,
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
        "verdict": review.verdict.value,
        "notes": len(review.notes),
        "unplaced": review.unplaced,
        "dropped": review.dropped,
        "revision_ordinal": snapshot.revision_ordinal,
    }


__all__ = ["record"]
