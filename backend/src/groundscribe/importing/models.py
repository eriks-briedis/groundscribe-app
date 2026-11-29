"""The tables that hold a batch between its preview and its commit."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.accounts.models import User
from groundscribe.db import Base, UTCDateTime
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.projects.models import Project


class StagedUpload(Base):
    """A file sent ahead of the preview that will name it, kept until ``expires_at``.

    The bytes are a snapshot like any other stored content; its row goes with
    this one, and the blob when ``groundscribe storage prune`` next runs.
    """

    __tablename__ = "staged_uploads"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey(User.id, name="fk_staged_uploads_user_id_users", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_name: Mapped[str] = mapped_column(String, nullable=False)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey(ArtifactSnapshot.id, name="fk_staged_uploads_snapshot_id_artifact_snapshots"),
        nullable=False,
    )
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)


class StagedImport(Base):
    """A previewed batch, and once committed what committing did.

    ``items`` holds each item as it was previewed, with the snapshot of its
    bytes (see :class:`~groundscribe.importing.items.StagedItem`): committing
    reads these and never anything sent again. ``result`` is set by the commit
    and is what committing the same batch again returns. ``staged_bytes`` is
    what the batch holds of its own, which counts against the user's share:
    an item that names an upload counts with the upload.
    """

    __tablename__ = "staged_imports"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey(User.id, name="fk_staged_imports_user_id_users", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey(Project.id, name="fk_staged_imports_project_id_projects", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, nullable=False)
    staged_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    committed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


__all__ = ["StagedImport", "StagedUpload"]
