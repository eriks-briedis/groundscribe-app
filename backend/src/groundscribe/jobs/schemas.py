"""A job as data: what a handler is given and what a caller is told.

Validates directly from the row, and is frozen: it describes the job at the
moment it was read, and outlives the transaction that read it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from groundscribe.jobs.enums import JobStatus


class Job(BaseModel):
    """One unit of queued work, as stored and as reported."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: str
    kind: str
    status: JobStatus = JobStatus.PENDING
    user_id: str | None = None
    project_id: str | None = None
    article_id: str | None = None
    dedupe_key: str
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    attempts: int = 0
    max_attempts: int = 1
    claimed_by: str | None = None
    claimed_at: datetime | None = None
    heartbeat_at: datetime | None = None
    created_at: datetime
    completed_at: datetime | None = None
    superseded_by_id: str | None = None
    error_type: str | None = None
    error_message: str | None = None


__all__ = ["Job"]
