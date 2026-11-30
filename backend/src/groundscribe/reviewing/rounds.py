"""What the editor is told of the rounds before this one: what it found, and what became of it.

A writer goes through a review, decides about its notes and asks for another. An editor that
does not know the first round raises its notes again. So the newest rounds, up to
``MAX_EARLIER_ROUNDS``, are told to the editor, each note with what the writer did about it in
plain words, worked out at the moment the new review starts. Nothing here reads the sources or
the claims.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.projects.models import Project
from groundscribe.reviewing.enums import (
    NoteStatus,
    NoteWeight,
    ReviewNoteKind,
    ReviewVerdict,
)
from groundscribe.reviewing.ledger import ReviewLedger
from groundscribe.reviewing.limits import (
    MAX_EARLIER_BODY_CHARS,
    MAX_EARLIER_NOTES,
    MAX_EARLIER_QUOTE_CHARS,
    MAX_EARLIER_ROUNDS,
)
from groundscribe.reviewing.models import ReviewNote

DISCARDED = "the writer decided against this"
CHANGED = "the writer changed the text for this"
TAKEN_UP = "the writer took this up and has not changed the text yet"
REMOVED = "the writer took this up and then removed it"
UNDECIDED = "the writer left this undecided"


@dataclass(frozen=True)
class EarlierNote:
    """A note of an earlier round, and what became of it."""

    kind: ReviewNoteKind
    weight: NoteWeight
    #: What the writer did about it, in words for the editor.
    outcome: str
    #: The passage it was about as the article had it; empty for the whole article.
    quote: str
    #: What the note asked for.
    body: str
    #: The writer decided against it, and that is final.
    discarded: bool


@dataclass(frozen=True)
class EarlierRound:
    round: int
    verdict: ReviewVerdict
    notes: tuple[EarlierNote, ...]


def earlier_rounds(session: Session, project: Project) -> tuple[EarlierRound, ...]:
    """The newest rounds of the project's reviews, the oldest of them first."""
    ledger = ReviewLedger(session)
    comments = {comment.id: comment.status for comment in CommentLedger(session).live(project)}
    newest = ledger.reviews(project)[:MAX_EARLIER_ROUNDS]
    return tuple(
        EarlierRound(
            round=review.round,
            verdict=review.verdict,
            notes=tuple(_note(note, comments) for note in ledger.notes(review)[:MAX_EARLIER_NOTES]),
        )
        for review in reversed(newest)
    )


def outcome_of(note: ReviewNote, comments: dict[str, CommentStatus]) -> str:
    """What the writer did about the note, given the status of each comment still in the article."""
    match note.status:
        case NoteStatus.DISCARDED:
            return DISCARDED
        case NoteStatus.OPEN:
            return UNDECIDED
        case NoteStatus.ACCEPTED:
            status = None if note.comment_id is None else comments.get(note.comment_id)
            if status is None:
                return REMOVED
            return CHANGED if status is CommentStatus.APPLIED else TAKEN_UP
    raise AssertionError(note.status)  # pragma: no cover


def _note(note: ReviewNote, comments: dict[str, CommentStatus]) -> EarlierNote:
    return EarlierNote(
        kind=note.kind,
        weight=note.weight,
        outcome=outcome_of(note, comments),
        quote=note.quote,
        body=note.body,
        discarded=note.status is NoteStatus.DISCARDED,
    )


def told(note: EarlierNote) -> tuple[str, str]:
    """The passage and the words of the note as the editor is told them: on one line each, and cut
    where they pass what an earlier note is allowed to take of the prompt."""
    return (
        _shortened(note.quote, MAX_EARLIER_QUOTE_CHARS),
        _shortened(note.body, MAX_EARLIER_BODY_CHARS),
    )


def _shortened(text: str, limit: int) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else f"{line[: limit - 1]}…"


def decided_against(rounds: Sequence[EarlierRound]) -> list[EarlierNote]:
    """The notes the writer discarded in the rounds shown, which are not to be raised again."""
    return [note for told in rounds for note in told.notes if note.discarded]


__all__ = [
    "CHANGED",
    "DISCARDED",
    "REMOVED",
    "TAKEN_UP",
    "UNDECIDED",
    "EarlierNote",
    "EarlierRound",
    "decided_against",
    "earlier_rounds",
    "outcome_of",
    "told",
]
