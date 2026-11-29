"""One item of a staged batch: how it was previewed, and what committing needs of it."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from groundscribe.importing.schemas import PreviewAction, PreviewItem
from groundscribe.sources.origin import Origin


class StagedItem(BaseModel):
    """An item as it was previewed, kept in the batch's row.

    Alongside the preview's answer it holds what committing needs and must not
    ask for again: the name the file was read under, where it came from, and the
    snapshot that holds its bytes. A rejected item has no snapshot.
    """

    index: int
    title: str
    action: PreviewAction
    reason: str | None = None
    source_id: str | None = None
    size_bytes: int | None = None
    content_hash: str | None = None
    format: str | None = None
    file_name: str | None = None
    snapshot_id: str | None = None
    origin: str | None = None
    origin_revision: str | None = None
    origin_author: str | None = None
    origin_recorded_at: datetime | None = None

    @classmethod
    def rejected(cls, index: int, title: str, reason: str) -> StagedItem:
        return cls(index=index, title=title, action=PreviewAction.REJECTED, reason=reason)

    def previewed(self) -> PreviewItem:
        """The part of the item a preview shows."""
        return PreviewItem(
            index=self.index,
            title=self.title,
            action=self.action,
            reason=self.reason,
            source_id=self.source_id,
            size_bytes=self.size_bytes,
            content_hash=self.content_hash,
            format=self.format,
        )

    def where_from(self) -> Origin:
        return Origin(
            location=self.origin,
            revision=self.origin_revision,
            author=self.origin_author,
            recorded_at=self.origin_recorded_at,
        )


__all__ = ["StagedItem"]
