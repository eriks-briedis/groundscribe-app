"""How often a stream's text is passed on and the job is asked whether it was cancelled.

A model writes a token at a time, and each event and each question about the
job is a database transaction. Neither is worth one per token. Every job that
streams a model's answer to the writer (a draft, a revision) paces it here.
"""

from __future__ import annotations

from collections.abc import Callable
from time import monotonic

#: A stream is shown to the writer in pieces of at least this many characters,
#: or whatever has arrived after this many seconds, never one piece per token.
DELTA_CHARS = 200
DELTA_SECONDS = 0.4

#: How often a stream asks whether the job was cancelled.
CANCEL_CHECK_SECONDS = 0.5


class Deltas:
    """Collects streamed text and hands it on in pieces.

    A piece goes on once ``DELTA_CHARS`` characters have collected, or when text
    arrives ``DELTA_SECONDS`` after the last piece went. :meth:`flush` hands on
    what is left. The pieces in order are exactly the text that arrived.
    """

    def __init__(self, emit: Callable[[str], None], *, clock: Callable[[], float] = monotonic):
        self._emit = emit
        self._clock = clock
        self._pending: list[str] = []
        self._size = 0
        self._last = clock()

    def add(self, text: str) -> None:
        self._pending.append(text)
        self._size += len(text)
        if self._size >= DELTA_CHARS or self._clock() - self._last >= DELTA_SECONDS:
            self.flush()

    def flush(self) -> None:
        if not self._pending:
            return
        text = "".join(self._pending)
        self._pending.clear()
        self._size = 0
        self._last = self._clock()
        self._emit(text)


def throttled(
    check: Callable[[], bool], *, clock: Callable[[], float] = monotonic
) -> Callable[[], bool]:
    """``check``, asked at most once every ``CANCEL_CHECK_SECONDS``; once true it stays true."""
    asked: float | None = None
    stopped = False

    def ask() -> bool:
        nonlocal asked, stopped
        now = clock()
        if not stopped and (asked is None or now - asked >= CANCEL_CHECK_SECONDS):
            asked = now
            stopped = check()
        return stopped

    return ask


__all__ = ["Deltas", "throttled"]
