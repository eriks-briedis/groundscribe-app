"""The shapes the routes for the editorial review accept and return."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from groundscribe.api.comment_schemas import EditTargetRange, Entered
from groundscribe.comments.enums import CommentScope
from groundscribe.reviewing.enums import NoteDecision, NoteStatus, ReviewNoteKind, ReviewVerdict


class StartReviewRequest(BaseModel):
    """What the editor is asked to bear in mind."""

    #: The writer's line for the editor, kept for the next review. Left out or ``null``: the
    #: line that was kept is used. An empty one clears it.
    brief: Entered | None = None


class ReviewStarted(BaseModel):
    """The job to follow, at ``GET /jobs/{job_id}/events``."""

    job_id: str


class RunningReview(BaseModel):
    """A review that is waiting or running."""

    job_id: str


class ReviewNoteOut(BaseModel):
    """One note of a review."""

    id: str
    kind: ReviewNoteKind
    #: What to change and why, as an instruction the writer could hand on as a comment.
    body: str
    scope: CommentScope
    #: The passage the note is about, as the article has it; empty for the whole article.
    quote: str
    #: Where the passage was found when the review was written; ``null`` for the whole article.
    target: EditTargetRange | None
    status: NoteStatus
    #: The comment an accepted note became; ``null`` unless it is accepted. The writer may
    #: have removed that comment since.
    comment_id: str | None


class ReviewOut(BaseModel):
    """The latest review of the article."""

    id: str
    verdict: ReviewVerdict
    summary: str
    #: The line the writer gave the editor for this review, if any.
    brief: str | None
    #: The saved revision of the article it was written from.
    revision_ordinal: int
    #: The saved revision the article is at now; the article has changed since the review
    #: when it is not the same.
    current_revision_ordinal: int
    created_at: datetime
    #: In the order the editor gave them, the most important first.
    notes: list[ReviewNoteOut]


class ReviewState(BaseModel):
    """Where the review of the article stands."""

    #: The writer's line for the editor, as kept for the next review.
    brief: str | None
    running: RunningReview | None
    review: ReviewOut | None


class NoteDecisionRequest(BaseModel):
    """What the writer decided about a note."""

    decision: NoteDecision
    #: The comment an accepted note became, made first through the comment routes.
    comment_id: Entered | None = None


__all__ = [
    "NoteDecisionRequest",
    "ReviewNoteOut",
    "ReviewOut",
    "ReviewStarted",
    "ReviewState",
    "RunningReview",
    "StartReviewRequest",
]
