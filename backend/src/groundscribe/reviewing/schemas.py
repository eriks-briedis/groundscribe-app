"""What the model must return: the editor's review."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints

from groundscribe.comments.enums import CommentScope
from groundscribe.comments.limits import MAX_BODY_CHARS, MAX_QUOTE_CHARS
from groundscribe.reviewing.enums import EditorNoteKind, ReviewVerdict
from groundscribe.reviewing.limits import MAX_SUMMARY_CHARS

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


__all__ = ["Body", "EditorNote", "EditorReview", "Quote", "Summary"]
