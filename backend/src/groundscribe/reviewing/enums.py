"""The review's vocabulary, stored by value."""

from __future__ import annotations

from enum import StrEnum


class ReviewVerdict(StrEnum):
    """Whether the editor thinks the article can be published."""

    READY = "ready"
    NEARLY_READY = "nearly_ready"
    NOT_READY = "not_ready"


class EditorNoteKind(StrEnum):
    """What a note the editor writes is about: the writing, never whether the facts hold.

    The model is offered these and no others. The kinds a stored note may have are
    :class:`ReviewNoteKind`, which also reads the ``accuracy`` of the notes of earlier reviews.
    """

    #: The order of the parts, the line of the argument, the opening and the ending.
    STRUCTURE = "structure"
    #: A passage a reader would not follow, including a contradiction within the article.
    CLARITY = "clarity"
    #: Grammar, word choice, repetition, sentence rhythm.
    LANGUAGE = "language"
    #: Voice, tone, length and pacing of a passage.
    STYLE = "style"
    #: Something the reader needs to follow the piece and the article lacks.
    MISSING = "missing"
    #: Something the article is better without.
    CUT = "cut"


class ReviewNoteKind(StrEnum):
    """What a stored note of a review is about."""

    #: The order of the parts, or what a part does there.
    STRUCTURE = "structure"
    #: A passage a reader would not follow.
    CLARITY = "clarity"
    #: A statement that is wrong, unsupported or out of date. Only the notes of the reviews
    #: written before the editor was told to leave the facts to the claim check have it.
    ACCURACY = "accuracy"
    #: Grammar, word choice, repetition, sentence rhythm.
    LANGUAGE = "language"
    #: Voice, tone, wording, length of a passage.
    STYLE = "style"
    #: Something the reader needs and the article lacks.
    MISSING = "missing"
    #: Something the article is better without.
    CUT = "cut"


class NoteWeight(StrEnum):
    """How much a note matters to publishing."""

    #: Publication should wait for it: a reader would be lost, misled or put off.
    MUST = "must"
    #: Polish the article can be published without.
    COULD = "could"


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


__all__ = [
    "EditorNoteKind",
    "NoteDecision",
    "NoteStatus",
    "NoteWeight",
    "ReviewNoteKind",
    "ReviewVerdict",
]
