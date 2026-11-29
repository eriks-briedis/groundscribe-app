"""How a job that could not go on is told to the writer.

Each kind of job the writer waits for ends in a failure with its own subclass of
:class:`JobStopped`, whose message is a whole sentence for the writer. Whatever
else ends a job (a worker that vanished, a fault nobody foresaw) is kept in the
job and the log, and the writer is told to try again.
"""

from __future__ import annotations

from typing import ClassVar, Self

#: What a provenance operation says when the writer stopped the job it was made for.
CANCELLED = "Cancelled by the writer."


class JobStopped(Exception):
    """The job could not go on; the message is the sentence the writer is shown."""

    #: What the writer calls the work: "The check stopped: ..."
    subject: ClassVar[str]

    @classmethod
    def because(cls, reason: str) -> Self:
        """The stop for a failure whose ``reason`` is already a sentence for the writer."""
        return cls(f"The {cls.subject} stopped: {reason if reason.endswith('.') else f'{reason}.'}")

    @classmethod
    def unexpected(cls) -> Self:
        """The stop for a failure nobody foresaw. The log keeps what it was."""
        return cls(cls.unexpected_sentence())

    @classmethod
    def unexpected_sentence(cls) -> str:
        return f"The {cls.subject} stopped because of an unexpected error. Try again."


__all__ = ["CANCELLED", "JobStopped"]
