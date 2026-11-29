"""How a check that could not go on is told to the writer."""

from __future__ import annotations

from typing import ClassVar

from groundscribe.jobs.stopped import JobStopped


class CheckStopped(JobStopped):
    """The check could not go on; the message is the sentence the writer is shown."""

    subject: ClassVar[str] = "check"


__all__ = ["CheckStopped"]
