"""Checking what the model answered against the article it was asked about, and not believing it.

The model returns a verdict, a summary and notes with the passages they quote. The code decides
what is kept: at most ``MAX_NOTES`` notes, in the order given; a note about a passage keeps
that passage only if it is found in one block of the article (see
:mod:`groundscribe.reviewing.locating`), and otherwise becomes a note on the whole article that
says which passage it was about. Nothing is repaired or guessed, but for the tags the prompt
defused, which are put back in case the model copied them.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.comments.enums import CommentScope
from groundscribe.comments.limits import MAX_BODY_CHARS
from groundscribe.comments.models import RangeTarget
from groundscribe.document import Block, Document, blocks
from groundscribe.prompts.delimiters import restore
from groundscribe.reviewing.editor import QUOTED_TAGS
from groundscribe.reviewing.enums import NoteWeight, ReviewNoteKind, ReviewVerdict
from groundscribe.reviewing.limits import MAX_CONTEXT_CHARS, MAX_NOTES
from groundscribe.reviewing.locating import locate
from groundscribe.reviewing.repeats import Decided, without_repeats
from groundscribe.reviewing.schemas import EditorNote, EditorReview


@dataclass(frozen=True)
class PlacedNote:
    """A note as it is kept."""

    kind: ReviewNoteKind
    weight: NoteWeight
    body: str
    scope: CommentScope
    #: The passage as the article has it; empty for a note on the whole article.
    quote: str
    #: Where the passage is; ``None`` for a note on the whole article.
    target: RangeTarget | None


@dataclass(frozen=True)
class Verified:
    """The review as it is kept for the writer."""

    verdict: ReviewVerdict
    summary: str
    notes: tuple[PlacedNote, ...]
    #: Notes about a passage that is not in the article, or not in one block of it, which
    #: were kept as notes on the whole article.
    unplaced: int
    #: Notes the model gave beyond ``MAX_NOTES``.
    dropped: int
    #: Notes about a passage the writer had decided against, which were left out.
    repeated: int


def verify(review: EditorReview, document: Document, decided: Decided | None = None) -> Verified:
    """The review as it is kept, with each note placed in the blocks of ``document``.

    A note the writer already decided against (``decided``) is left out and counted.
    """
    article = blocks(document)
    wanted, repeats = without_repeats(review.notes[:MAX_NOTES], decided or Decided(()))
    placed = [_place(note, article) for note in wanted]
    return Verified(
        verdict=review.verdict,
        summary=_restored(review.summary),
        notes=tuple(note for note, _ in placed),
        unplaced=sum(1 for _, found in placed if not found),
        dropped=max(0, len(review.notes) - MAX_NOTES),
        repeated=len(repeats),
    )


def _place(note: EditorNote, article: list[Block]) -> tuple[PlacedNote, bool]:
    """The note as it is kept, and whether it is about a passage that was found, or about the
    whole article to begin with."""
    body = _restored(note.body)
    quote = _restored(note.quote)
    kind = ReviewNoteKind(note.kind.value)
    if note.scope is CommentScope.ARTICLE or not quote:
        return PlacedNote(kind, note.weight, body, CommentScope.ARTICLE, "", None), True
    target = locate(article, quote)
    if target is not None:
        return PlacedNote(
            kind, note.weight, body, CommentScope.SELECTION, target["quote"], target
        ), True
    words = _with_context(quote, body)
    return PlacedNote(kind, note.weight, words, CommentScope.ARTICLE, "", None), False


def _with_context(quote: str, body: str) -> str:
    """The note's words for the whole article, beginning with the passage it was about, if the
    words with it still fit a comment."""
    passage = " ".join(quote.split())
    if len(passage) > MAX_CONTEXT_CHARS:
        passage = f"{passage[: MAX_CONTEXT_CHARS - 1]}…"
    words = f'About "{passage}": {body}'
    return words if len(words) <= MAX_BODY_CHARS else body


def _restored(text: str) -> str:
    return restore(text, *QUOTED_TAGS)


__all__ = ["PlacedNote", "Verified", "verify"]
