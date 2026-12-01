"""Why a request to revise the article was refused, and how a revision that could not be
written is told to the writer.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import ClassVar

from groundscribe.accounts.errors import Conflict, InvalidInput, TooManyAttempts
from groundscribe.jobs.stopped import JobStopped
from groundscribe.revising.limits import MAX_NOTES_CHARS, MAX_NOTES_PER_REVISION

TOO_LONG = "The article is too long to revise in one go. Use comments on parts of it instead."
NOTES_CHANGED = "the notes changed while the article was being revised"
NO_CHANGE = "The model proposed no change. Reword the notes and try again."
UNUSABLE_ANSWER = "the model sent back no article"
TABLE_CHANGED = (
    "The model changed a table of the article, or added one, and tables are changed by hand. "
    "Try again."
)


def no_change(note: str | None) -> str:
    """What the writer is told when the model proposed no change: its own words if it gave any."""
    return f"The model proposed no change: {note}" if note else NO_CHANGE


class RevisionStopped(JobStopped):
    """The revision could not be written; the message is the sentence the writer is shown."""

    subject: ClassVar[str] = "revision"


class NoNotes(InvalidInput):
    """No pending note on the whole article."""

    def __init__(self) -> None:
        super().__init__("There are no notes on the whole article.")


class NotRevisable(InvalidInput):
    """A named note is not a pending note on the whole article, or is not the project's."""

    def __init__(self) -> None:
        super().__init__(
            "Only notes on the whole article that are waiting for an answer can be revised.",
            field="comment_ids",
        )


class TooManyNotes(InvalidInput):
    """More notes are named than one revision can answer."""

    def __init__(self) -> None:
        super().__init__(
            f"A revision can answer up to {MAX_NOTES_PER_REVISION} notes, "
            f"{MAX_NOTES_CHARS:,} characters together. Name fewer.",
            field="comment_ids",
        )


class NothingToRevise(InvalidInput):
    """The article has no text."""

    def __init__(self) -> None:
        super().__init__("There is nothing to revise yet.")


class SomethingIsBeingWritten(Conflict):
    """A revision, a draft or a run of edits is waiting or running for the article."""

    def __init__(self) -> None:
        super().__init__(
            "Something is still being written for this article. Wait for it or stop it."
        )


class RevisionNotWaiting(Conflict):
    """The revision a decision names is not the one waiting for the writer."""

    def __init__(self) -> None:
        super().__init__("That revision is no longer waiting.")


class TooManyRevisions(TooManyAttempts):
    """Too many revisions of one article in the last minute. The API answers 429."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(
            retry_after,
            message="Too many revisions in a short time. Wait a moment and try again.",
        )


__all__ = [
    "NOTES_CHANGED",
    "NO_CHANGE",
    "TABLE_CHANGED",
    "TOO_LONG",
    "UNUSABLE_ANSWER",
    "NoNotes",
    "NotRevisable",
    "NothingToRevise",
    "RevisionNotWaiting",
    "RevisionStopped",
    "SomethingIsBeingWritten",
    "TooManyNotes",
    "TooManyRevisions",
    "no_change",
]
