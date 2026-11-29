"""Comment and proposal enumerations, stored by value."""

from __future__ import annotations

from enum import StrEnum


class CommentStatus(StrEnum):
    """Where a comment's instruction stands."""

    #: Waiting for an edit, or for a revision of the article, to be proposed.
    PENDING = "pending"
    #: An edit, or a revision of the article, was proposed and is waiting for the writer.
    PROPOSED = "proposed"
    #: The writer accepted the edit, or the revision.
    APPLIED = "applied"


class CommentScope(StrEnum):
    """What a comment is about."""

    #: A passage of the article: the comment has a mark in the document.
    SELECTION = "selection"
    #: The article as a whole: a note with no mark and no passage, answered by revising the
    #: whole article.
    ARTICLE = "article"


class ProposalStatus(StrEnum):
    """What became of a proposed edit."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    #: The text changed, so the edit can no longer be placed.
    STALE = "stale"


class DecisionKind(StrEnum):
    """What the writer's app tells the server about a proposal."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    #: An accepted edit taken back.
    UNDONE = "undone"
    #: The app could not place the edit.
    STALE = "stale"


__all__ = ["CommentScope", "CommentStatus", "DecisionKind", "ProposalStatus"]
