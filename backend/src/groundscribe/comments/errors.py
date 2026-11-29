"""Why a request about comments or proposals was refused.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from groundscribe.accounts.errors import Conflict, InvalidInput, NotFound
from groundscribe.comments.limits import MAX_BODY_CHARS, MAX_COMMENTS_PER_PROJECT


class NoSuchComment(NotFound):
    def __init__(self) -> None:
        super().__init__("No such comment.")


class NoSuchProposal(NotFound):
    def __init__(self) -> None:
        super().__init__("No such edit.")


class NotAnId(InvalidInput):
    """A comment's id is not a UUID."""

    def __init__(self) -> None:
        super().__init__("A comment id must be a UUID.", field="comment_id")


class EmptyBody(InvalidInput):
    def __init__(self) -> None:
        super().__init__("Write what the model should do with the text.", field="body")


class BodyTooLong(InvalidInput):
    def __init__(self) -> None:
        super().__init__(f"A comment can be up to {MAX_BODY_CHARS} characters.", field="body")


class QuoteOfArticleNote(InvalidInput):
    """A note on the whole article was given a quote: it is about no passage."""

    def __init__(self) -> None:
        super().__init__("A note on the whole article has no quoted text.", field="quote")


class ScopeChanged(Conflict):
    """A comment about a passage cannot become a note on the whole article, or the reverse."""

    def __init__(self) -> None:
        super().__init__(
            "A note on the whole article cannot become a comment on a passage, or the reverse. "
            "Add a new one instead."
        )


class TooManyComments(Conflict):
    def __init__(self) -> None:
        super().__init__(
            f"An article can hold {MAX_COMMENTS_PER_PROJECT} comments. Remove one to add another."
        )


class CommentApplied(Conflict):
    """The edit for the comment was accepted: its words are history now."""

    def __init__(self) -> None:
        super().__init__("The edit for this comment was accepted. Add a new comment instead.")


class NoteApplied(Conflict):
    """The revision for the note was accepted: its words are history now."""

    def __init__(self) -> None:
        super().__init__("The revision for this note was accepted. Add a new note instead.")


class CannotAccept(Conflict):
    def __init__(self) -> None:
        super().__init__("Only an edit that is waiting for a decision can be accepted.")


class CannotReject(Conflict):
    def __init__(self) -> None:
        super().__init__("Only an edit that is waiting or out of date can be rejected.")


class CannotUndo(Conflict):
    def __init__(self) -> None:
        super().__init__("Only an accepted edit can be undone.")


class CannotMarkStale(Conflict):
    def __init__(self) -> None:
        super().__init__("Only an edit that is waiting for a decision can be marked out of date.")


__all__ = [
    "BodyTooLong",
    "CannotAccept",
    "CannotMarkStale",
    "CannotReject",
    "CannotUndo",
    "CommentApplied",
    "EmptyBody",
    "NoSuchComment",
    "NoSuchProposal",
    "NotAnId",
    "NoteApplied",
    "QuoteOfArticleNote",
    "ScopeChanged",
    "TooManyComments",
]
