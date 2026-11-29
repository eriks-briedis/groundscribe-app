"""Why a request for a draft was refused.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import ClassVar

from groundscribe.accounts.errors import InvalidInput, TooManyAttempts
from groundscribe.jobs.stopped import JobStopped


class DraftStopped(JobStopped):
    """The draft could not be written; the message is the sentence the writer is shown."""

    subject: ClassVar[str] = "draft"


class NothingToDraftFrom(InvalidInput):
    """No pointers, no notes and no source text."""

    def __init__(self) -> None:
        super().__init__(
            "Say what the article should cover, or add a source to draft from.",
            field="pointers",
        )


class UnknownSource(InvalidInput):
    """A chosen source is not in the project."""

    def __init__(self) -> None:
        super().__init__("One of the chosen sources is not in this project.", field="source_ids")


class TooManyDrafts(TooManyAttempts):
    """Too many drafts of one article in the last minute. The API answers 429."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(
            retry_after,
            message="Too many drafts in a short time. Wait a moment and try again.",
        )


__all__ = ["DraftStopped", "NothingToDraftFrom", "TooManyDrafts", "UnknownSource"]
