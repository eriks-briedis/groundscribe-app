"""Keeping a program's files and previewed batches until they are used or expire.

The bytes are stored as snapshots in the content store, which is what keeps
``groundscribe storage prune`` from collecting them while they are wanted: a
blob a snapshot row names is never unreferenced. When a row expires its
snapshots are deleted with it, and the blob is left for the next prune, as with
every other deleted content.

Expired rows are removed when somebody stages something, whoever's they are:
nothing else runs periodically, and a row that waits for its own owner to come
back would wait for ever.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from itertools import batched

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.db import serialise
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.importing.errors import StagingFull
from groundscribe.importing.items import StagedItem
from groundscribe.importing.limits import MAX_LIVE_PREVIEWS, MAX_STAGED_BYTES, UPLOAD_LIFETIME
from groundscribe.importing.models import StagedImport, StagedUpload
from groundscribe.storage.blob_store import BlobStorage
from groundscribe.storage.snapshot_store import SnapshotStore

#: How many expired rows one call removes, so that no request is made to do a backlog's work.
_PURGE_BATCH = 100

#: How many rows one DELETE names, under every database's parameter limit.
_DELETE_BATCH = 500


class Staging:
    """Staged uploads and batches. Bound to a session; never commits."""

    def __init__(self, session: Session, blobs: BlobStorage, *, clock: Clock) -> None:
        self._session = session
        self._snapshots = SnapshotStore(session, blobs)
        self._clock = clock

    def stage_upload(self, user_id: str, *, file_name: str, data: bytes) -> StagedUpload:
        """Keep ``data`` for a day under an id a preview can name it by."""
        self.purge_expired()
        self.make_room(user_id, len(data))
        snapshot = self._snapshots.write(artifact_type=ArtifactType.STAGED_IMPORT, content=data)
        now = self._clock()
        upload = StagedUpload(
            id=uuid.uuid4().hex,
            user_id=user_id,
            file_name=file_name,
            snapshot_id=snapshot.id,
            size_bytes=snapshot.size,
            content_hash=snapshot.content_hash,
            created_at=now,
            expires_at=now + UPLOAD_LIFETIME,
        )
        self._session.add(upload)
        self._session.flush()
        return upload

    def upload(self, user_id: str, upload_id: str) -> StagedUpload | None:
        """The user's unexpired upload, or ``None``: another user's is not found either."""
        row = self._session.get(StagedUpload, upload_id)
        if row is None or row.user_id != user_id or row.expires_at <= self._clock():
            return None
        return row

    def make_room(self, user_id: str, more: int) -> None:
        """Refuse, if ``more`` bytes would take the user past their share.

        A rule about several rows, so two requests at once cannot both pass it.
        """
        serialise(self._session, f"staging:{user_id}")
        if self._staged_bytes(user_id) + more > MAX_STAGED_BYTES:
            raise StagingFull()

    def write(self, data: bytes) -> ArtifactSnapshot:
        return self._snapshots.write(artifact_type=ArtifactType.STAGED_IMPORT, content=data)

    def share(self, snapshot_id: str) -> ArtifactSnapshot:
        """A snapshot of its own for bytes that an upload already holds."""
        return self._snapshots.share(self._session.get_one(ArtifactSnapshot, snapshot_id))

    def read(self, snapshot_id: str) -> bytes:
        return self._snapshots.read(self._session.get_one(ArtifactSnapshot, snapshot_id))

    def release(self, snapshot_ids: Iterable[str]) -> None:
        """Delete the snapshot rows; the bytes stay until the next prune."""
        for batch in batched(set(snapshot_ids), _DELETE_BATCH):
            self._session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id.in_(batch)))

    def purge_expired(self) -> None:
        """Remove what has expired, up to a batch of uploads and a batch of previews.

        By statements on ids and not by deleting the objects read: two requests that purge at
        once read the same rows, and the one that comes second must find them gone without
        complaint, which deleting an object the database no longer has would not do.
        """
        now = self._clock()
        uploads = self._session.execute(
            select(StagedUpload.id, StagedUpload.snapshot_id)
            .where(StagedUpload.expires_at <= now)
            .limit(_PURGE_BATCH)
        ).all()
        batches = list(
            self._session.scalars(
                select(StagedImport).where(StagedImport.expires_at <= now).limit(_PURGE_BATCH)
            )
        )
        self._remove(
            upload_ids=[row.id for row in uploads],
            batch_ids=[batch.id for batch in batches],
            snapshots=[
                *(row.snapshot_id for row in uploads),
                *(snapshot for batch in batches for snapshot in _snapshot_ids_of(batch)),
            ],
        )

    def keep_previews_within_the_cap(self, user_id: str) -> None:
        """Make room for one more preview of the user's by removing their oldest beyond the cap."""
        held = list(
            self._session.scalars(
                select(StagedImport)
                .where(StagedImport.user_id == user_id)
                .order_by(StagedImport.created_at.desc(), StagedImport.id)
            )
        )
        surplus = held[MAX_LIVE_PREVIEWS - 1 :]
        self._remove(
            upload_ids=[],
            batch_ids=[batch.id for batch in surplus],
            snapshots=[snapshot for batch in surplus for snapshot in _snapshot_ids_of(batch)],
        )

    def _remove(self, *, upload_ids: list[str], batch_ids: list[str], snapshots: list[str]) -> None:
        for ids in batched(upload_ids, _DELETE_BATCH):
            self._session.execute(delete(StagedUpload).where(StagedUpload.id.in_(ids)))
        for ids in batched(batch_ids, _DELETE_BATCH):
            self._session.execute(delete(StagedImport).where(StagedImport.id.in_(ids)))
        # The rows first: an upload's snapshot is a foreign key of its row.
        self.release(snapshots)

    def _staged_bytes(self, user_id: str) -> int:
        now = self._clock()
        uploads = self._session.execute(
            select(func.coalesce(func.sum(StagedUpload.size_bytes), 0)).where(
                StagedUpload.user_id == user_id, StagedUpload.expires_at > now
            )
        ).scalar_one()
        batches = self._session.execute(
            select(func.coalesce(func.sum(StagedImport.staged_bytes), 0)).where(
                StagedImport.user_id == user_id, StagedImport.expires_at > now
            )
        ).scalar_one()
        return int(uploads) + int(batches)


def staged_snapshot_ids(session: Session, *conditions: ColumnElement[bool]) -> set[str]:
    """The snapshots held by the previewed batches the conditions choose."""
    return {
        snapshot_id
        for batch in session.scalars(select(StagedImport).where(*conditions))
        for snapshot_id in _snapshot_ids_of(batch)
    }


def _snapshot_ids_of(batch: StagedImport) -> list[str]:
    items = (StagedItem.model_validate(item) for item in batch.items)
    return [item.snapshot_id for item in items if item.snapshot_id is not None]


__all__ = ["Staging", "staged_snapshot_ids"]
