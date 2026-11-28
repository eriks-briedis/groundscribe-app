"""SQLAlchemy ORM models for the domain.

String primary keys and non-native, value-stored enums, so the DDL is portable
between SQLite and PostgreSQL.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.db import Base, enum_column
from groundscribe.domain.enums import ArtifactType


class ArtifactSnapshot(Base):
    """Immutable, content-addressed reference to a stored artefact.

    Content is held in the blob store (identified by ``content_hash`` /
    ``content_location``); this row is its metadata and lineage. Superseding an
    artefact never mutates a snapshot — it inserts a new one whose
    ``parent_snapshot_id`` links back.

    ``created_by_operation_id`` names the operation that wrote it, when one did.
    A plain string rather than a foreign key: a snapshot is written before the
    row that will point at it, and the operation table points back at snapshots.
    """

    __tablename__ = "artifact_snapshots"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_by_operation_id: Mapped[str | None] = mapped_column(String, nullable=True)
    artifact_type: Mapped[ArtifactType] = mapped_column(enum_column(ArtifactType), nullable=False)
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    content_location: Mapped[str] = mapped_column(String, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("artifact_snapshots.id"), nullable=True
    )


__all__ = ["ArtifactSnapshot"]
