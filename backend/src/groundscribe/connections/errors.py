"""Why a connection request was refused.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta

from groundscribe.accounts.errors import Conflict, TooManyAttempts


class NoModelConnection(Conflict):
    """The user has no saved connection, and something needs one.

    Named ``connection`` as the input it is about, so that a client tells it from
    any other 409 by the ``field`` of the answer and not by its words.
    """

    def __init__(self) -> None:
        super().__init__("Add a model connection in Settings first.", field="connection")


class NothingToKeep(Conflict):
    """The form asked to keep a stored key, and there is no stored connection."""

    def __init__(self) -> None:
        super().__init__("There is no saved connection to keep the API key of. Enter the key.")


class KeyUnreadable(Conflict):
    """A key is saved and this server cannot read it: the keys it was encrypted with are gone."""

    def __init__(self) -> None:
        super().__init__(
            "The saved key can no longer be read on this server. Enter the key again in Settings."
        )


class AlreadyTesting(Conflict):
    """A test for this user is still running."""

    def __init__(self) -> None:
        super().__init__("A test is already running.")


class TooManyTests(TooManyAttempts):
    """The user started too many tests in the last minute. The API answers 429."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(
            retry_after,
            message="Too many tests in a short time. Wait a moment and try again.",
        )


__all__ = [
    "AlreadyTesting",
    "KeyUnreadable",
    "NoModelConnection",
    "NothingToKeep",
    "TooManyTests",
]
