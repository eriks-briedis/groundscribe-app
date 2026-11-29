"""What a source revision holds, read back: its bytes, its text, its segments."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.sources.enums import RevisionStatus
from groundscribe.sources.errors import NotReady
from groundscribe.sources.models import SourceRevision, SourceSegment
from groundscribe.storage.blob_store import BlobStorage
from groundscribe.storage.snapshot_store import SnapshotStore


class SourceReader:
    """Bound to a session; reads only."""

    def __init__(self, session: Session, blobs: BlobStorage) -> None:
        self._session = session
        self._snapshots = SnapshotStore(session, blobs)

    def original(self, revision: SourceRevision) -> bytes:
        """The bytes as they were uploaded."""
        return self._read(revision.original_snapshot_id)

    def text(self, revision: SourceRevision) -> str:
        """The whole extracted text that segment offsets point into."""
        if revision.status is not RevisionStatus.READY or revision.text_snapshot_id is None:
            raise NotReady("This revision has no text to give: it has not been read.")
        return self._read(revision.text_snapshot_id).decode("utf-8")

    def segments(
        self,
        revision: SourceRevision,
        *,
        offset: int,
        limit: int,
        around: int | None = None,
        before: int | None = None,
    ) -> list[SourceSegment]:
        """A page of segments in order.

        With ``around``, the page is centred on that segment. With ``before``, it
        is the ``limit`` segments that come just before that ordinal, still in
        ascending order.
        """
        if before is not None:
            earlier = self._session.scalars(
                select(SourceSegment)
                .where(SourceSegment.revision_id == revision.id, SourceSegment.ordinal < before)
                .order_by(SourceSegment.ordinal.desc())
                .limit(limit)
            )
            return list(reversed(list(earlier)))
        if around is not None:
            offset = max(0, around - limit // 2)
        return list(
            self._session.scalars(
                select(SourceSegment)
                .where(SourceSegment.revision_id == revision.id)
                .order_by(SourceSegment.ordinal)
                .offset(offset)
                .limit(limit)
            )
        )

    def text_hashes(self, revision: SourceRevision) -> list[str]:
        """The hash of each segment's text, in order."""
        return list(
            self._session.scalars(
                select(SourceSegment.text_hash)
                .where(SourceSegment.revision_id == revision.id)
                .order_by(SourceSegment.ordinal)
            )
        )

    def _read(self, snapshot_id: str) -> bytes:
        return self._snapshots.read(self._session.get_one(ArtifactSnapshot, snapshot_id))


__all__ = ["SourceReader"]
