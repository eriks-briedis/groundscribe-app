"""The jobs table and the events recorded against each job."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.accounts.models import User
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.jobs.enums import JobStatus
from groundscribe.projects.models import Article, Project


class Job(Base):
    """One unit of background work, waiting for or held by a worker.

    Two keys, and the pair is the whole deduplication design:

    - ``dedupe_key`` is what the work *is*, and it stays on the row forever.
    - ``active_key`` is the same string only while the job is claimable, and it
      is unique. Clearing it on a terminal status lets the same work be enqueued
      again later while making two live jobs for the same work impossible.

    A nullable unique column rather than a partial unique index, because it is
    enforced identically on SQLite and PostgreSQL.

    ``user_id`` is the owner, empty for work that belongs to the system rather
    than to a person. ``project_id`` is the project the work is for, when it is
    for one; deleting the project clears it rather than deleting the job. ``article_id`` is
    the article, for work that is one article's (a check, a draft, a revision, a review);
    reading a source and testing a connection have none. Deleting the article clears it too.
    """

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("active_key", name="uq_jobs_active_key"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    # A name, not an enum: the worker dispatches on it through a table of
    # handlers, and a closed column type would need a migration per new kind.
    kind: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus), default=JobStatus.PENDING, nullable=False, index=True
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey(User.id, name="fk_jobs_user_id_users"), nullable=True, index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey(Project.id, name="fk_jobs_project_id_projects", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    article_id: Mapped[str | None] = mapped_column(
        ForeignKey(Article.id, name="fk_jobs_article_id_articles", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dedupe_key: Mapped[str] = mapped_column(String, nullable=False)
    active_key: Mapped[str | None] = mapped_column(String, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default=dict, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default=dict, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    claimed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # The liveness signal: a worker that stops updating it has stopped.
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    superseded_by_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    error_type: Mapped[str | None] = mapped_column(String, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String, nullable=True)


class JobEvent(Base):
    """One thing that happened to a job, in order.

    ``sequence`` is the event's position in its job's history. It is what a
    reconnecting progress stream resumes from, so it is unique per job and does
    not depend on clock resolution.
    """

    __tablename__ = "job_events"
    __table_args__ = (UniqueConstraint("job_id", "sequence", name="uq_job_events_job_sequence"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


__all__ = ["Job", "JobEvent"]
