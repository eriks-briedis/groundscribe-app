"""How a run of edits that could not go on is told to the writer, and why a request for one is
refused.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import ClassVar

from groundscribe.accounts.errors import Conflict, InvalidInput, TooManyAttempts
from groundscribe.comments.limits import MAX_COMMENTS_PER_RUN
from groundscribe.jobs.stopped import JobStopped

#: What a comment says when its run could not make an edit for it.
MARK_MISSING = "The commented text is no longer in the article."
NO_CHANGE = "The model proposed no change. Reword the comment and try again."
TOO_LONG = "The commented text is too long to rewrite in one go. Comment on a shorter passage."
#: The web app recognises this sentence to say it is no failure
#: (``frontend/src/screens/editor/comments/cards.ts``): change both together.
IN_A_TABLE = (
    "The commented text is in a table, which the model does not change. Change the table by hand."
)
INSTRUCTIONS_TOO_LONG = (
    "The comments on this text say too much to answer together. Shorten or remove some of them."
)
UNUSABLE_ANSWER = "The model's answer could not be used. Try again."
CUT_OFF_ANSWER = (
    "The model ran out of room before it finished this edit. "
    "Try again, or comment on a shorter passage."
)
DECLINED = "The model declined to write this edit. Reword the comment and try again."


def no_change(note: str | None) -> str:
    """What a comment says when the model proposed no change: its own words if it gave any."""
    return f"The model proposed no change: {note}" if note else NO_CHANGE


class EditsStopped(JobStopped):
    """The run could not go on; the message is the sentence the writer is shown."""

    subject: ClassVar[str] = "edits"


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


class ArticleNote(InvalidInput):
    """A named comment is a note on the whole article, which no edit of a passage answers."""

    def __init__(self) -> None:
        super().__init__(
            "A note on the whole article is answered by revising the article.",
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
    "INSTRUCTIONS_TOO_LONG",
    "IN_A_TABLE",
    "MARK_MISSING",
    "NO_CHANGE",
    "TOO_LONG",
    "UNUSABLE_ANSWER",
    "ArticleNote",
    "EditsRunning",
    "EditsStopped",
    "NotFixable",
    "NothingToFix",
    "TooManyEditRequests",
    "TooManyToFix",
    "no_change",
]
