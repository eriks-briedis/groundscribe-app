"""The job subsystem's vocabulary.

Persisted verbatim, so renaming a member rewrites the meaning of rows already on
disk.
"""

from __future__ import annotations

from enum import StrEnum


class JobStatus(StrEnum):
    """Where a queued unit of work has got to.

    ``SUPERSEDED`` is distinct from the other endings: a job replaced by a newer
    request is neither cancelled (nobody stopped it) nor failed (nothing went
    wrong). It is work the system decided not to do, and saying so keeps the
    queue auditable.
    """

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"

    @property
    def is_terminal(self) -> bool:
        """Whether no worker will touch this job again."""
        return self in _TERMINAL


_TERMINAL = frozenset(
    {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.SUPERSEDED}
)


__all__ = ["JobStatus"]
