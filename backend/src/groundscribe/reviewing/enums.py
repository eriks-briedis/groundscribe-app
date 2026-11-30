"""The review's vocabulary, stored by value."""

from __future__ import annotations

from enum import StrEnum


class ReviewVerdict(StrEnum):
    """Whether the editor thinks the article can be published."""

    READY = "ready"
    NEARLY_READY = "nearly_ready"
    NOT_READY = "not_ready"


class ReviewNoteKind(StrEnum):
    """What a note of the review is about."""

    #: The order of the parts, or what a part does there.
    STRUCTURE = "structure"
    #: A passage a reader would not follow.
    CLARITY = "clarity"
    #: A statement that is wrong, unsupported or out of date.
    ACCURACY = "accuracy"
    #: Voice, wording, length of a passage.
    STYLE = "style"
    #: Something the reader needs and the article lacks.
    MISSING = "missing"
    #: Something the article is better without.
    CUT = "cut"


class NoteStatus(StrEnum):
    """What the writer did with a note."""

    OPEN = "open"
    #: The writer made it a comment.
    ACCEPTED = "accepted"
    DISCARDED = "discarded"


class NoteDecision(StrEnum):
    """What the writer's app tells the server about a note."""

    ACCEPTED = "accepted"
    DISCARDED = "discarded"
    #: A decided note put back to open.
    REOPENED = "reopened"


__all__ = ["NoteDecision", "NoteStatus", "ReviewNoteKind", "ReviewVerdict"]
