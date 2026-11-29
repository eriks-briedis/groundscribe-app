"""How a run of edits that could not go on is told to the writer, and why a request for one is
refused.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta

from groundscribe.accounts.errors import Conflict, InvalidInput, TooManyAttempts
from groundscribe.comments.limits import MAX_COMMENTS_PER_RUN

#: What the writer is told of a failure nobody foresaw. The log keeps what it was.
UNEXPECTED = "The edits stopped because of an unexpected error. Try again."

#: What a comment says when its run could not make an edit for it.
MARK_MISSING = "The commented text is no longer in the article."
NO_CHANGE = "The model proposed no change. Reword the comment and try again."
TOO_LONG = "The commented text is too long to rewrite in one go. Comment on a shorter passage."
UNUSABLE_ANSWER = "The model's answer could not be used. Try again."
CUT_OFF_ANSWER = (
    "The model ran out of room before it finished this edit. "
    "Try again, or comment on a shorter passage."
)
DECLINED = "The model declined to write this edit. Reword the comment and try again."


class EditsStopped(Exception):
    """The run could not go on; the message is the sentence the writer is shown."""

    @classmethod
    def because(cls, reason: str) -> EditsStopped:
        """The stop for a failure whose ``reason`` is already a sentence for the writer."""
        return cls(f"The edits stopped: {reason if reason.endswith('.') else f'{reason}.'}")


class NothingToFix(InvalidInput):
    def __init__(self) -> None:
        super().__init__("There are no pending comments.")


class NotFixable(InvalidInput):
    """A named comment does not exist, is not in the article, or is not waiting for an edit."""

    def __init__(self) -> None:
        super().__init__(
            "Only comments that are in the article and waiting for an edit can be fixed.",
            field="comment_ids",
        )


class TooManyToFix(InvalidInput):
    def __init__(self) -> None:
        super().__init__(
            f"Name up to {MAX_COMMENTS_PER_RUN} comments to fix at once.", field="comment_ids"
        )


class EditsRunning(Conflict):
    def __init__(self) -> None:
        super().__init__("Edits are still being written. Wait for them or stop them.")


class TooManyEditRequests(TooManyAttempts):
    """Too many requests for edits for one article in the last minute. The API answers 429."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(
            retry_after,
            message="Too many requests for edits in a short time. Wait a moment and try again.",
        )


__all__ = [
    "CUT_OFF_ANSWER",
    "DECLINED",
    "MARK_MISSING",
    "NO_CHANGE",
    "TOO_LONG",
    "UNEXPECTED",
    "UNUSABLE_ANSWER",
    "EditsRunning",
    "EditsStopped",
    "NotFixable",
    "NothingToFix",
    "TooManyEditRequests",
    "TooManyToFix",
]
