"""What the review routes share: the review as it is told, and how it is made."""

from __future__ import annotations

from sqlalchemy.orm import Session

from groundscribe.api.comment_schemas import EditTargetRange
from groundscribe.api.review_schemas import ReviewNoteOut, ReviewOut, ReviewState, RunningReview
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project
from groundscribe.projects.revisions import RevisionLog
from groundscribe.reviewing.ledger import ReviewLedger
from groundscribe.reviewing.models import Review, ReviewNote
from groundscribe.reviewing.request import review_key


def note_out(note: ReviewNote) -> ReviewNoteOut:
    return ReviewNoteOut(
        id=note.id,
        kind=note.kind,
        weight=note.weight,
        body=note.body,
        scope=note.scope,
        quote=note.quote,
        target=None if note.target is None else EditTargetRange.model_validate(note.target),
        status=note.status,
        comment_id=note.comment_id,
    )


def review_out(ledger: ReviewLedger, review: Review, current_revision_ordinal: int) -> ReviewOut:
    return ReviewOut(
        id=review.id,
        round=review.round,
        verdict=review.verdict,
        summary=review.summary,
        brief=review.brief,
        revision_ordinal=review.revision_ordinal,
        current_revision_ordinal=current_revision_ordinal,
        created_at=review.created_at,
        notes=[note_out(note) for note in ledger.notes(review)],
    )


def review_state(session: Session, revisions: RevisionLog, project: Project) -> ReviewState:
    """The writer's line, the review that is running, and the latest one that finished."""
    ledger = ReviewLedger(session)
    live = JobQueue(session).active(review_key(project.id))
    latest = ledger.latest(project)
    return ReviewState(
        brief=project.review_brief,
        running=None if live is None else RunningReview(job_id=live.id),
        review=None
        if latest is None
        else review_out(ledger, latest, revisions.head(project).ordinal),
    )


__all__ = ["note_out", "review_out", "review_state"]
