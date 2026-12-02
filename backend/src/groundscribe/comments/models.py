"""The comment, edit proposal and proposal-comment tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, TypedDict

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.comments.enums import CommentScope, CommentStatus, ProposalStatus
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.projects.models import Article


class RangeTarget(TypedDict):
    """Text inside one block: its id and a range of its plain text, in UTF-16 offsets.

    ``code`` is true when the block is a code block: ``original`` and ``replacement``
    of the proposal are then raw text, not Markdown.
    """

    kind: Literal["range"]
    block_id: str
    start: int
    end: int
    quote: str
    code: bool


class BlocksTarget(TypedDict):
    """Whole blocks, consecutive in document order; ``quote`` is their plain texts joined by a
    blank line.

    ``in_place`` is false when they are adjacent siblings, which the replacement may
    replace by any number of blocks. It is true when they are not (list items, a
    paragraph and a list): the replacement then has one block for each, and each is
    replaced where it stands.
    """

    kind: Literal["blocks"]
    block_ids: list[str]
    quote: str
    in_place: bool


Target = RangeTarget | BlocksTarget


class Comment(Base):
    """What the writer asked the model to do with a selected passage, or with the whole article.

    ``id`` is the ``commentId`` of the mark in the document, made by the web app,
    and is unique within the article. ``quote`` is the passage as selected, for
    showing the comment when its mark is far away. ``detached_at`` is set while
    a save of the document no longer holds the mark.

    A comment whose ``scope`` is ``article`` is a note on the whole article: it has no
    mark and no quote, so nothing in the document can detach it.
    """

    __tablename__ = "comments"

    article_id: Mapped[str] = mapped_column(
        ForeignKey(Article.id, name="fk_comments_article_id_articles", ondelete="CASCADE"),
        primary_key=True,
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    #: What it is about. A row written before there were notes on the whole article reads as a
    #: comment on a passage, which is what every one of them is.
    scope: Mapped[CommentScope] = mapped_column(
        enum_column(CommentScope),
        nullable=False,
        default=CommentScope.SELECTION,
        server_default=CommentScope.SELECTION.value,
    )
    status: Mapped[CommentStatus] = mapped_column(enum_column(CommentStatus), nullable=False)
    #: A sentence from the last attempt that did not end in a proposal.
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    detached_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class EditProposal(Base):
    """An edit the model proposed, for the web app to apply if the writer accepts it.

    ``original`` and ``replacement`` are Markdown; an empty ``replacement``
    deletes the text. ``in_scope`` is false for a suggestion about text the
    commented passage does not cover. ``job_id`` is the run that made it.
    ``revision_ordinal`` is the saved revision it was written against.
    """

    __tablename__ = "edit_proposals"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    article_id: Mapped[str] = mapped_column(
        ForeignKey(Article.id, name="fk_edit_proposals_article_id_articles", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    in_scope: Mapped[bool] = mapped_column(Boolean, nullable=False)
    target: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    original: Mapped[str] = mapped_column(Text, nullable=False)
    replacement: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(String, nullable=True)
    unverified_figures: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False)
    revision_ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ProposalStatus] = mapped_column(enum_column(ProposalStatus), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class EditProposalComment(Base):
    """A comment a proposal answers. A proposal can answer several."""

    __tablename__ = "edit_proposal_comments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["article_id", "comment_id"],
            ["comments.article_id", "comments.id"],
            name="fk_edit_proposal_comments_comments",
            ondelete="CASCADE",
        ),
    )

    proposal_id: Mapped[str] = mapped_column(
        ForeignKey(
            EditProposal.id,
            name="fk_edit_proposal_comments_proposal_id_edit_proposals",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    comment_id: Mapped[str] = mapped_column(String, primary_key=True)
    article_id: Mapped[str] = mapped_column(String, nullable=False, index=True)


__all__ = [
    "BlocksTarget",
    "Comment",
    "EditProposal",
    "EditProposalComment",
    "RangeTarget",
    "Target",
]
