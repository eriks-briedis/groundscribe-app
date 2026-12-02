"""SQLAlchemy ORM models for provenance.

Two tables. An :class:`Operation` is one thing the application was asked to do
that involves a model — check these claims, propose these edits. A
:class:`ModelInvocation` is one call made on its behalf, including the calls
that failed::

    Operation
      └── ModelInvocation (self-chained retry/repair attempts)
            └── request / raw / parsed response snapshots

Real foreign keys rather than an event blob: "which prompt and which model
produced this?" must be answerable by traversal.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.accounts.models import User
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.projects.models import Article, Project
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus, RetryType


class Operation(Base):
    """One model-backed unit of work, and how it ended.

    ``kind`` is a plain string, the way a job's is: the set of operations grows
    with the product, and a closed column type would need a migration each time.

    ``user_id`` is the owner, empty when the operation was not started for a
    person. ``project_id`` is the project it worked on, when there was one, and
    ``article_id`` the article, when it worked on one; deleting either clears it and
    keeps the record of the model calls.

    ``job_id`` is the background job the operation ran for, when there was one. A
    plain string, as it is wherever else a job is named: the job's row is not what
    this record depends on. Operations written before the column existed have none.
    """

    __tablename__ = "operations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey(User.id, name="fk_operations_user_id_users"), nullable=True, index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey(Project.id, name="fk_operations_project_id_projects", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    article_id: Mapped[str | None] = mapped_column(
        ForeignKey(Article.id, name="fk_operations_article_id_articles", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    job_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    status: Mapped[OperationStatus] = mapped_column(
        enum_column(OperationStatus), default=OperationStatus.RUNNING, nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)


class ModelInvocation(Base):
    """A single call to a model, including the attempts that failed.

    There is no retry-count column by design: attempts chain through
    ``parent_invocation_id`` and each says *why* it exists via ``retry_type``.

    ``api_type`` is the wire dialect the call was made in and ``model`` the
    exact model id; ``model_connection_id`` names the stored connection the call
    went through, when there was one. A plain string until that table exists.
    """

    __tablename__ = "model_invocations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    operation_id: Mapped[str] = mapped_column(
        ForeignKey("operations.id"), nullable=False, index=True
    )
    parent_invocation_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_invocations.id"), nullable=True
    )
    attempt_ordinal: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    retry_type: Mapped[RetryType | None] = mapped_column(enum_column(RetryType), nullable=True)
    outcome: Mapped[InvocationOutcome] = mapped_column(
        enum_column(InvocationOutcome), nullable=False
    )
    api_type: Mapped[str] = mapped_column(String, nullable=False)
    model: Mapped[str] = mapped_column(String, nullable=False)
    model_connection_id: Mapped[str | None] = mapped_column(String, nullable=True)
    template_id: Mapped[str] = mapped_column(String, nullable=False)
    template_version: Mapped[str] = mapped_column(String, nullable=False)
    # Separate references, never one "response" column: a response that parses
    # but fails validation must survive next to its repaired successor.
    request_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("artifact_snapshots.id"), nullable=True
    )
    raw_response_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("artifact_snapshots.id"), nullable=True
    )
    parsed_response_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("artifact_snapshots.id"), nullable=True
    )
    # What the call consumed. Recorded per attempt, failed ones included: an
    # operation that reported only its accepted calls would under-report exactly
    # the ones that needed repairing.
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Components of the two totals above, not additions to them. Nullable: a
    # provider that did not break the figure out and one that broke it out as
    # nothing are different facts.
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String, nullable=True)


__all__ = ["ModelInvocation", "Operation"]
