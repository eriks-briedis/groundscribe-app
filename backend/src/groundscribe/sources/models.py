"""The source, source revision and source segment tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.projects.models import Project
from groundscribe.sources.enums import LocatorKind, RevisionStatus, SegmentKind, SourceRole


class Source(Base):
    """One file or pasted text in a project.

    ``name`` is what the writer sees: the file's name, or the title of pasted
    text. ``origin`` is where the original lives, as whoever brought it said:
    a path in a repository, an address, a record reference. It is also what
    recognises the same source on a later import, and it is only ever shown:
    nothing opens it. ``media_type`` and ``current_revision_id`` follow the
    latest revision; the revision is nullable only because the two tables
    point at each other.

    A source is reached only through its project, which is how it is owned.
    """

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey(Project.id, name="fk_sources_project_id_projects", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    origin: Mapped[str | None] = mapped_column(String, nullable=True)
    media_type: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[SourceRole] = mapped_column(enum_column(SourceRole), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    current_revision_id: Mapped[str | None] = mapped_column(
        # Added after both tables exist, since each references the other.
        ForeignKey(
            "source_revisions.id",
            name="fk_sources_current_revision_id_source_revisions",
            use_alter=True,
        ),
        nullable=True,
    )


class SourceRevision(Base):
    """One version of a source's file, and what reading it produced.

    ``original_snapshot_id`` holds the uploaded bytes exactly as they came;
    ``text_snapshot_id`` the extracted text that segment offsets point into,
    once there is one. ``file_name`` is the name the file arrived with, which
    decides how it is read; the source's own name can be changed later.

    ``job_id`` is the extraction job while the revision is ``processing``. It
    names no foreign key: a job is a log that outlives nothing here.

    ``origin_revision`` (a commit, a version label), ``origin_author`` and
    ``origin_recorded_at`` say which version of the original this revision is,
    as whoever brought it said, and are null for a file added in the web app.
    """

    __tablename__ = "source_revisions"
    __table_args__ = (
        UniqueConstraint("source_id", "ordinal", name="uq_source_revisions_source_ordinal"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    source_id: Mapped[str] = mapped_column(
        ForeignKey(Source.id, name="fk_source_revisions_source_id_sources", ondelete="CASCADE"),
        nullable=False,
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    file_name: Mapped[str] = mapped_column(String, nullable=False)
    original_snapshot_id: Mapped[str] = mapped_column(
        ForeignKey(
            ArtifactSnapshot.id, name="fk_source_revisions_original_snapshot_id_artifact_snapshots"
        ),
        nullable=False,
    )
    text_snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            ArtifactSnapshot.id, name="fk_source_revisions_text_snapshot_id_artifact_snapshots"
        ),
        nullable=True,
    )
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[RevisionStatus] = mapped_column(enum_column(RevisionStatus), nullable=False)
    status_detail: Mapped[str | None] = mapped_column(String, nullable=True)
    locator_kind: Mapped[LocatorKind] = mapped_column(enum_column(LocatorKind), nullable=False)
    segment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    origin_revision: Mapped[str | None] = mapped_column(String, nullable=True)
    origin_author: Mapped[str | None] = mapped_column(String, nullable=True)
    origin_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    extracted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SourceSegment(Base):
    """One passage of a revision's extracted text, with where it came from.

    ``char_start`` and ``char_end`` are Python string indexes into the
    revision's whole extracted text, end exclusive, so
    ``text[char_start:char_end] == segment.text``. ``locator`` is what a person
    is told: a line range, a page and paragraph, a paragraph, or a table row.
    """

    __tablename__ = "source_segments"
    __table_args__ = (
        UniqueConstraint("revision_id", "ordinal", name="uq_source_segments_revision_ordinal"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    revision_id: Mapped[str] = mapped_column(
        ForeignKey(
            SourceRevision.id,
            name="fk_source_segments_revision_id_source_revisions",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[SegmentKind] = mapped_column(enum_column(SegmentKind), nullable=False)
    text: Mapped[str] = mapped_column(String, nullable=False)
    text_hash: Mapped[str] = mapped_column(String, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    locator: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)


__all__ = ["Source", "SourceRevision", "SourceSegment"]
