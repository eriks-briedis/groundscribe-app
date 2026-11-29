"""How a check that could not go on is told to the writer."""

from __future__ import annotations

#: What the writer is told of a failure nobody foresaw. The log keeps what it was.
UNEXPECTED = "The check stopped because of an unexpected error. Try again."


class CheckStopped(Exception):
    """The check could not go on; the message is the sentence the writer is shown."""

    @classmethod
    def because(cls, reason: str) -> CheckStopped:
        """The stop for a failure whose ``reason`` is already a sentence for the writer."""
        return cls(f"The check stopped: {reason if reason.endswith('.') else f'{reason}.'}")


__all__ = ["UNEXPECTED", "CheckStopped"]
