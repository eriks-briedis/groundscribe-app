"""Why a request to read the traces of model calls was refused.

The refusals reuse the accounts errors' shape: a sentence for the person and, when it is
about one input, its name as ``field``. A trace that belongs to somebody else is "not
found", exactly as one that does not exist.
"""

from __future__ import annotations

from groundscribe.accounts.errors import InvalidInput, NotFound


class NoSuchOperation(NotFound):
    def __init__(self) -> None:
        super().__init__("No such operation.")


class NoSuchCall(NotFound):
    def __init__(self) -> None:
        super().__init__("No such model call.")


class InvalidCursor(InvalidInput):
    """A page was asked for after a place that no page of this list ended at."""

    def __init__(self) -> None:
        super().__init__(
            "This is not a place in the list. Start again from the top.", field="before"
        )


__all__ = ["InvalidCursor", "NoSuchCall", "NoSuchOperation"]
