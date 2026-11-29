"""Turning stored rows into what the tools answer."""

from __future__ import annotations

from groundscribe.mcp_server.schemas import SourceContent, SourceEntry
from groundscribe.sources.formats import kind_of
from groundscribe.sources.models import Source, SourceRevision


def source_entry(source: Source, revision: SourceRevision) -> SourceEntry:
    return SourceEntry(
        id=source.id,
        title=source.name,
        origin=source.origin,
        format=kind_of(revision.file_name).format.value,
        status=revision.status,
        status_detail=revision.status_detail,
        char_count=revision.char_count,
        content_hash=revision.content_hash,
        revision=revision.ordinal,
        origin_revision=revision.origin_revision,
        updated_at=source.updated_at,
    )


def source_content(
    source: Source, revision: SourceRevision, *, text: str, offset: int, limit: int
) -> SourceContent:
    """The source with ``limit`` characters of its text from ``offset``."""
    shown = text[offset : offset + limit]
    return SourceContent(
        **source_entry(source, revision).model_dump(),
        origin_author=revision.origin_author,
        origin_recorded_at=revision.origin_recorded_at,
        text=shown,
        total_chars=len(text),
        truncated=offset + len(shown) < len(text),
    )


__all__ = ["source_content", "source_entry"]
