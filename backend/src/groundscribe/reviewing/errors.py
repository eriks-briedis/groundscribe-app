"""Why a request for a review, or a decision about its notes, was refused, and how a review that
could not be written is told to the writer.

The refusals reuse the accounts errors' shape: a sentence for the person and, when it is about
one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import ClassVar

from groundscribe.accounts.errors import Conflict, InvalidInput, NotFound, TooManyAttempts
from groundscribe.jobs.stopped import JobStopped
from groundscribe.reviewing.limits import MAX_BRIEF_CHARS

TOO_LONG = "the article is too long for one review"
NO_TEXT = "the article has no text to review"


class ReviewStopped(JobStopped):
    """The review could not be written; the message is the sentence the writer is shown."""

    subject: ClassVar[str] = "review"


class NothingToReview(InvalidInput):
    """The article has no text."""

    def __init__(self) -> None:
        super().__init__("There is nothing to review yet.")


class BriefTooLong(InvalidInput):
    """The writer's line for the editor is longer than the editor is given."""

    def __init__(self) -> None:
        super().__init__(
            f"The line for the editor can be up to {MAX_BRIEF_CHARS} characters.", field="brief"
        )


class ReviewInProgress(Conflict):
    """A review of the article is waiting or running."""

    def __init__(self) -> None:
        super().__init__("A review of this article is already under way. Wait for it or stop it.")


class NoSuchNote(NotFound):
    def __init__(self) -> None:
        super().__init__("No such note.")


class NoteDecided(Conflict):
    """An open note was asked to be decided and it is not open."""

    def __init__(self) -> None:
        super().__init__("This note has been decided already.")


class NoteOpen(Conflict):
    """A note that is open was asked to be reopened."""

    def __init__(self) -> None:
        super().__init__("Only a note that was decided can be reopened.")


class CommentNotNamed(InvalidInput):
    """A note was accepted without saying which comment it became."""

    def __init__(self) -> None:
        super().__init__("Name the comment this note became.", field="comment_id")


class CommentNotAllowed(InvalidInput):
    """A comment was named for a decision that makes none."""

    def __init__(self) -> None:
        super().__init__("Only an accepted note names a comment.", field="comment_id")


class NoSuchCommentForNote(InvalidInput):
    """The comment a note is said to have become is not in the project."""

    def __init__(self) -> None:
        super().__init__("That comment is not in this article.", field="comment_id")


class TooManyReviews(TooManyAttempts):
    """Too many reviews of one article in the last minute. The API answers 429."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(
            retry_after,
            message="Too many reviews in a short time. Wait a moment and try again.",
        )


__all__ = [
    "NO_TEXT",
    "TOO_LONG",
    "BriefTooLong",
    "CommentNotAllowed",
    "CommentNotNamed",
    "NoSuchCommentForNote",
    "NoSuchNote",
    "NoteDecided",
    "NoteOpen",
    "NothingToReview",
    "ReviewInProgress",
    "ReviewStopped",
    "TooManyReviews",
]
