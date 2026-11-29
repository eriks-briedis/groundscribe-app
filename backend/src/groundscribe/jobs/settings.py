"""How many jobs a worker runs at once, on this installation."""

from __future__ import annotations

import os
from collections.abc import Mapping

WORKER_JOBS_ENV = "GROUNDSCRIBE_WORKER_JOBS"

DEFAULT_WORKER_JOBS = 4


def worker_jobs(environ: Mapping[str, str] | None = None) -> int:
    """The number of jobs a worker runs at once: the setting, or :data:`DEFAULT_WORKER_JOBS`.

    A value that is not a whole number of at least 1 is a refusal to start, not
    the default: an operator who typed ``0`` or ``many`` and got four would not
    know what the worker was doing.
    """
    source = os.environ if environ is None else environ
    raw = source.get(WORKER_JOBS_ENV, "").strip()
    if not raw:
        return DEFAULT_WORKER_JOBS
    if not raw.isdecimal() or int(raw) < 1:
        raise ValueError(f"{WORKER_JOBS_ENV} must be a whole number of at least 1, not {raw!r}")
    return int(raw)


__all__ = ["DEFAULT_WORKER_JOBS", "WORKER_JOBS_ENV", "worker_jobs"]
