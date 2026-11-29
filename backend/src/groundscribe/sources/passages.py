"""The text of the sources a model may draw on, as it is before a selection is made.

Only the current revision of a source, and only if it was read. Which sources
are meant is a request's ``source_ids``: ``None`` is every source of the
project and an empty collection is none.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from groundscribe.sources.enums import RevisionStatus, SourceRole
from groundscribe.sources.models import Source, SourceRevision, SourceSegment


@dataclass(frozen=True)
class Passage:
    """A passage of a source's current revision, and which source it is of."""

    source_id: str
    source_name: str
    ordinal: int
    text: str


def ready_passages(
    session: Session, project_id: str, source_ids: Collection[str] | None, role: SourceRole
) -> tuple[Passage, ...]:
    """The passages of the sources of ``role`` that were read: sources in the order they were
    added, passages in their order in the source."""
    rows = session.execute(_ready(project_id, source_ids, role))
    return tuple(Passage(source, name, ordinal, text) for source, name, ordinal, text in rows)


def has_source_text(session: Session, project_id: str, source_ids: Collection[str] | None) -> bool:
    """Whether any source that is evidence has read text among ``source_ids``."""
    found = session.execute(_ready(project_id, source_ids, SourceRole.SOURCE).limit(1))
    return found.first() is not None


def any_unknown(session: Session, project_id: str, source_ids: Collection[str]) -> bool:
    """Whether one of ``source_ids`` is not a source of the project."""
    found = set(
        session.scalars(
            select(Source.id).where(Source.project_id == project_id, Source.id.in_(source_ids))
        )
    )
    return not set(source_ids) <= found


def _ready(
    project_id: str, source_ids: Collection[str] | None, role: SourceRole
) -> Select[str, str, int, str]:
    statement = (
        select(Source.id, Source.name, SourceSegment.ordinal, SourceSegment.text)
        .join(SourceRevision, SourceRevision.id == Source.current_revision_id)
        .join(SourceSegment, SourceSegment.revision_id == SourceRevision.id)
        .where(
            Source.project_id == project_id,
            Source.role == role,
            SourceRevision.status == RevisionStatus.READY,
        )
        .order_by(Source.created_at, Source.id, SourceSegment.ordinal)
    )
    if source_ids is not None:
        statement = statement.where(Source.id.in_(source_ids))
    return statement


__all__ = ["Passage", "any_unknown", "has_source_text", "ready_passages"]
