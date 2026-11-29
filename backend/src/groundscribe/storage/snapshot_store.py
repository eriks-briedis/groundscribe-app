"""Snapshot store: content-addressed artefacts.

Bridges the :class:`~groundscribe.storage.blob_store.BlobStore` (the bytes) and
the :class:`~groundscribe.domain.models.ArtifactSnapshot` table (what they are).
There is no in-place update path: an artefact is never mutated, only replaced
by a new snapshot.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.storage.blob_store import BlobStorage


class SnapshotStore:
    """Write-once artefact store over a session and a content-addressed blob store."""

    def __init__(self, session: Session, blob_store: BlobStorage) -> None:
        self._session = session
        self._blobs = blob_store

    def write(
        self,
        *,
        artifact_type: ArtifactType,
        content: bytes,
        created_by_operation_id: str | None = None,
    ) -> ArtifactSnapshot:
        """Persist ``content`` as a new snapshot and return it.

        The bytes are deduplicated by the blob store, so two snapshots of
        identical content share one blob and one ``content_hash`` while remaining
        distinct rows.
        """
        ref = self._blobs.put(content)
        snapshot = ArtifactSnapshot(
            id=uuid.uuid4().hex,
            artifact_type=artifact_type,
            schema_version=1,
            created_by_operation_id=created_by_operation_id,
            content_hash=ref.content_hash,
            content_location=ref.location,
            size=ref.size,
        )
        self._session.add(snapshot)
        self._session.flush()
        return snapshot

    def share(self, snapshot: ArtifactSnapshot) -> ArtifactSnapshot:
        """Another snapshot of the same bytes, so that either row can go without the other.

        Nothing is read or written in the blob store: both rows name one blob.
        """
        shared = ArtifactSnapshot(
            id=uuid.uuid4().hex,
            artifact_type=snapshot.artifact_type,
            schema_version=snapshot.schema_version,
            content_hash=snapshot.content_hash,
            content_location=snapshot.content_location,
            size=snapshot.size,
        )
        self._session.add(shared)
        self._session.flush()
        return shared

    def read(self, snapshot: ArtifactSnapshot) -> bytes:
        """Return the stored bytes for ``snapshot``."""
        return self._blobs.get(snapshot.content_hash)

    def verify(self, snapshot: ArtifactSnapshot) -> bool:
        """True iff the snapshot's stored bytes still hash to its ``content_hash``."""
        return self._blobs.verify(snapshot.content_hash)
