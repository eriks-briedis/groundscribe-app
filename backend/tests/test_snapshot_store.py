"""The snapshot store: immutable snapshots, superseded by forking, never by editing."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.storage.blob_store import content_hash
from groundscribe.storage.snapshot_store import SnapshotStore


def test_a_written_snapshot_can_be_read_back(snapshot_store: SnapshotStore) -> None:
    snapshot = snapshot_store.write(
        artifact_type=ArtifactType.RAW_RESPONSE,
        content=b'{"answer": 1}',
        created_by_operation_id="op-1",
    )

    assert snapshot.content_hash == content_hash(b'{"answer": 1}')
    assert snapshot.size == 13
    assert snapshot.created_by_operation_id == "op-1"
    assert snapshot.parent_snapshot_id is None
    assert snapshot_store.read(snapshot) == b'{"answer": 1}'


def test_identical_content_is_two_snapshots_over_one_blob(
    snapshot_store: SnapshotStore, db_session: Session
) -> None:
    first = snapshot_store.write(artifact_type=ArtifactType.RAW_RESPONSE, content=b"same")
    second = snapshot_store.write(artifact_type=ArtifactType.RAW_RESPONSE, content=b"same")

    assert first.id != second.id
    assert first.content_location == second.content_location
    assert db_session.get(ArtifactSnapshot, first.id) is first


def test_a_shared_snapshot_is_a_row_of_its_own_over_the_same_bytes(
    snapshot_store: SnapshotStore, db_session: Session
) -> None:
    original = snapshot_store.write(artifact_type=ArtifactType.STAGED_IMPORT, content=b"kept")

    shared = snapshot_store.share(original)
    db_session.delete(original)
    db_session.flush()

    assert shared.id != original.id
    assert (shared.content_hash, shared.content_location, shared.size) == (
        original.content_hash,
        original.content_location,
        4,
    )
    assert shared.artifact_type is ArtifactType.STAGED_IMPORT
    assert snapshot_store.read(shared) == b"kept"


def test_verify_notices_a_blob_that_changed_under_its_snapshot(
    snapshot_store: SnapshotStore, tmp_path: Path
) -> None:
    snapshot = snapshot_store.write(artifact_type=ArtifactType.RAW_RESPONSE, content=b"original")
    assert snapshot_store.verify(snapshot) is True

    (tmp_path / "blobs" / snapshot.content_location).write_bytes(b"tampered")

    assert snapshot_store.verify(snapshot) is False
