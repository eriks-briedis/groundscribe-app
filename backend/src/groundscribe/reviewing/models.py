"""The review and its notes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.comments.enums import CommentScope
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.projects.models import Article
from groundscribe.reviewing.enums import NoteStatus, NoteWeight, ReviewNoteKind, ReviewVerdict


class Review(Base):
    """What the editor made of the article, kept for the writer to go through.

    A row exists only for a review that finished. An article keeps its latest reviews, the
    newest ``MAX_KEPT_ROUNDS``, so that the editor can be told what it found before and what the
    writer did about it. ``round`` counts them from 1; a review the writer started over
    deletes the earlier ones and is round 1 again. ``job_id`` is the run that made it,
    ``revision_ordinal`` the saved revision of the article it read, and ``brief`` the line the
    writer gave the editor, if any.
    """

    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    article_id: Mapped[str] = mapped_column(
        ForeignKey(Article.id, name="fk_reviews_article_id_articles", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str] = mapped_column(String, nullable=False)
    #: A review made before rounds were kept is the first.
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    verdict: Mapped[ReviewVerdict] = mapped_column(enum_column(ReviewVerdict), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    brief: Mapped[str | None] = mapped_column(String, nullable=True)
    revision_ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class ReviewNote(Base):
    """One note of a review: what to change and why, about a passage or the whole article.

    ``position`` is the order the editor gave the notes in, the most important first. A note
    about a passage keeps the ``quote`` and, when it was found in the article, the ``target``
    it was found at, in the shape of a proposal's
    (:class:`~groundscribe.comments.models.RangeTarget`).
    ``comment_id`` is the comment an accepted note became.
    """

    __tablename__ = "review_notes"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    review_id: Mapped[str] = mapped_column(
        ForeignKey(Review.id, name="fk_review_notes_review_id_reviews", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    article_id: Mapped[str] = mapped_column(
        ForeignKey(Article.id, name="fk_review_notes_article_id_articles", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[ReviewNoteKind] = mapped_column(enum_column(ReviewNoteKind), nullable=False)
    #: A note written before notes were weighed reads as one the article can be published
    #: without: nobody judged that it should hold publication back.
    weight: Mapped[NoteWeight] = mapped_column(
        enum_column(NoteWeight),
        nullable=False,
        default=NoteWeight.COULD,
        server_default=NoteWeight.COULD.value,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[CommentScope] = mapped_column(enum_column(CommentScope), nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    target: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    status: Mapped[NoteStatus] = mapped_column(enum_column(NoteStatus), nullable=False)
    comment_id: Mapped[str | None] = mapped_column(String, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


__all__ = ["Review", "ReviewNote"]
