"""Why a source request was refused, and why a file cannot be read.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from groundscribe.accounts.errors import AccountError, Conflict
from groundscribe.sources.limits import MAX_SOURCES_PER_PROJECT, MAX_UPLOAD_BYTES


class TooLarge(AccountError):
    """The file is over the upload limit. The API answers 413."""

    def __init__(self) -> None:
        super().__init__(f"Files up to {MAX_UPLOAD_BYTES // 1024 // 1024} MB can be added.")


class SourceLimitReached(Conflict):
    def __init__(self) -> None:
        super().__init__(
            f"A project can hold {MAX_SOURCES_PER_PROJECT} sources. Remove one to add another."
        )


class NotRetryable(Conflict):
    """Only a revision that could not be read is read again."""


class NotReady(Conflict):
    """The revision has no text to give yet, or at all."""


class Unreadable(Exception):
    """The file is not one whose text can be read.

    The message is the sentence the person sees as the revision's detail.
    """


__all__ = [
    "NotReady",
    "NotRetryable",
    "SourceLimitReached",
    "TooLarge",
    "Unreadable",
]
