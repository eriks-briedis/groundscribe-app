"""What the model must return: the editor's review."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints, model_validator

from groundscribe.comments.enums import CommentScope
from groundscribe.comments.limits import MAX_BODY_CHARS, MAX_QUOTE_CHARS
from groundscribe.reviewing.enums import EditorNoteKind, NoteWeight, ReviewVerdict
from groundscribe.reviewing.limits import MAX_NOTES, MAX_SUMMARY_CHARS

#: Trimmed before its length is judged, so a reply of spaces is refused as empty.
Summary = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_SUMMARY_CHARS)
]
Body = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_BODY_CHARS)
]
Quote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_QUOTE_CHARS)]


class EditorNote(BaseModel):
    """One thing to change: what and why, about a passage or the whole article."""

    kind: EditorNoteKind
    #: ``must`` when publication should wait for it, ``could`` when the article can be published
    #: without it.
    weight: NoteWeight
    #: Written as an instruction the writer could hand on as a comment.
    body: Body
    scope: CommentScope
    #: The passage the note is about, copied exactly from the article; empty for the whole
    #: article.
    quote: Quote


class EditorReview(BaseModel):
    verdict: ReviewVerdict
    #: What works and what does not, as a few sentences.
    summary: Summary
    #: The most important first. Empty when there is nothing to change.
    notes: list[EditorNote]

    @model_validator(mode="after")
    def _verdict_agrees_with_the_notes(self) -> EditorReview:
        """``ready`` when no note holds publication back, and only then.

        Only the notes that are kept count, the first ``MAX_NOTES``. A verdict that says
        otherwise is sent back to the model like any answer that does not fit.
        """
        blocking = any(note.weight is NoteWeight.MUST for note in self.notes[:MAX_NOTES])
        if self.verdict is ReviewVerdict.READY and blocking:
            raise ValueError(
                'A verdict of "ready" cannot come with a note of weight "must": a note that '
                "publication should wait for means the article is not ready. Give those notes the "
                'weight "could" or leave them out, or give the verdict "nearly_ready" or '
                '"not_ready".'
            )
        if self.verdict is not ReviewVerdict.READY and not blocking:
            raise ValueError(
                f'A verdict of "{self.verdict.value}" needs at least one note of weight "must", '
                "a concrete reason publication should wait. If nothing needs to be settled before "
                'publishing, the verdict is "ready" and the notes that remain are "could".'
            )
        return self


__all__ = ["Body", "EditorNote", "EditorReview", "Quote", "Summary"]
