"""Notes the editor raises again that the writer already decided against.

The editor is told what the writer decided against, and told not to raise it again. A model
sometimes does, reworded. The code does not rely on being obeyed: a new note about the same
passage and of the same kind as a note the writer discarded in a round the editor was shown is
dropped, and counted. The comparison is of the passage (whitespace, quotation marks and
Markdown marks read alike) and the kind, and of nothing fuzzier: what a note says is for the
writer to judge.

A review is also checked after the drop: if what is left no longer agrees with its verdict (the
dropped notes were the only ones that held publication back), the answer is sent back to the
model, naming them, like any answer that does not fit.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import model_validator

from groundscribe.prompts.delimiters import JOINER
from groundscribe.reviewing.enums import NoteWeight, ReviewVerdict
from groundscribe.reviewing.limits import MAX_NOTES
from groundscribe.reviewing.locating import passage_key
from groundscribe.reviewing.rounds import EarlierNote
from groundscribe.reviewing.schemas import EditorNote
from groundscribe.reviewing.schemas import EditorReview as Review


class Decided:
    """The passages and kinds the writer decided against, as they are compared."""

    def __init__(self, notes: Sequence[EarlierNote]) -> None:
        self._keys = {
            (note.kind.value, passage_key(note.quote, from_markdown=False))
            for note in notes
            if note.quote.strip()
        }

    def __bool__(self) -> bool:
        return bool(self._keys)

    def repeats(self, note: EditorNote) -> bool:
        """Whether the note is one the writer decided against: the same kind, about the same
        passage. A note on the whole article has no passage and is never one."""
        if not note.quote.strip():
            return False
        quote = note.quote.replace(JOINER, "")
        return (note.kind.value, passage_key(quote, from_markdown=True)) in self._keys


def without_repeats(
    notes: Sequence[EditorNote], decided: Decided
) -> tuple[list[EditorNote], list[EditorNote]]:
    """The notes the writer has not decided against, and those it has, each in its order."""
    kept: list[EditorNote] = []
    dropped: list[EditorNote] = []
    for note in notes:
        (dropped if decided.repeats(note) else kept).append(note)
    return kept, dropped


def schema_for(notes: Sequence[EarlierNote]) -> type[Review]:
    """What the model must return, given the notes the writer decided against.

    The review itself, and with it a check that its verdict still agrees with the notes once
    the repeats are gone. Without any such note, just the review.
    """
    decided = Decided(notes)
    if not decided:
        return Review

    # Named as the review is, since that is the name the model's schema and the record carry.
    class EditorReview(Review):
        @model_validator(mode="after")
        def _agrees_without_repeats(self) -> EditorReview:
            kept, dropped = without_repeats(self.notes[:MAX_NOTES], decided)
            blocking = any(note.weight is NoteWeight.MUST for note in kept)
            if dropped and self.verdict is not ReviewVerdict.READY and not blocking:
                named = "; ".join(f'"{note.quote}"' for note in dropped)
                raise ValueError(
                    f"The writer already decided against the notes about {named}, so they are "
                    'dropped, and what remains has no note of weight "must". Give the verdict '
                    '"ready" and leave those notes out, or raise something new that a reader '
                    "would stumble on."
                )
            return self

    return EditorReview


__all__ = ["Decided", "schema_for", "without_repeats"]
