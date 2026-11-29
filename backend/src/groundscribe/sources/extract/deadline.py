"""How long reading one file may take.

A thread cannot be stopped from outside, so a reader stops itself: it asks its
:class:`Deadline` between pages, rows and blocks, and the file is refused as
too slow to read when time is up.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from groundscribe.sources.errors import Unreadable
from groundscribe.sources.limits import READ_TIME_LIMIT_SECONDS

TOO_SLOW = "The file took too long to read."


class Deadline:
    """The moment by which a reader has to be done."""

    def __init__(
        self,
        seconds: float = READ_TIME_LIMIT_SECONDS,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self._expires = clock() + seconds

    def check(self) -> None:
        """Raise :class:`~groundscribe.sources.errors.Unreadable` once time is up."""
        if self._clock() > self._expires:
            raise Unreadable(TOO_SLOW)


__all__ = ["TOO_SLOW", "Deadline"]
