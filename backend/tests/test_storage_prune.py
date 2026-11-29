"""Pruning: only bytes nothing refers to, and never ones a save may be about to name."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from groundscribe.accounts.enums import Role
from groundscribe.accounts.models import User
from groundscribe.domain.enums import ArtifactType
from groundscribe.importing.limits import UPLOAD_LIFETIME
from groundscribe.importing.staging import Staging
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.prune import GRACE, delete_unreferenced, unreferenced_blobs
from groundscribe.storage.snapshot_store import SnapshotStore

NOW = datetime(2026, 3, 4, 12, 0, tzinfo=UTC)


def _put(store: BlobStore, root: Path, content: bytes, *, age: timedelta) -> str:
    digest = store.put(content).content_hash
    used = (NOW - age).timestamp()
    os.utime(root / digest[:2] / digest[2:], (used, used))
    return digest


def test_only_old_blobs_no_snapshot_names_are_found(db_session: Session, tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    SnapshotStore(db_session, store).write(artifact_type=ArtifactType.DOCUMENT, content=b"kept")
    orphan = _put(store, tmp_path, b"orphan", age=GRACE + timedelta(minutes=1))
    _put(store, tmp_path, b"being saved", age=GRACE - timedelta(minutes=1))

    assert unreferenced_blobs(db_session, store, now=NOW) == [orphan]


def test_a_blob_put_again_since_it_was_found_is_not_deleted(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    reused = _put(store, tmp_path, b"reused", age=timedelta(days=1))
    gone = _put(store, tmp_path, b"gone", age=timedelta(days=1))
    os.utime(tmp_path / reused[:2] / reused[2:], (NOW.timestamp(), NOW.timestamp()))
    already_removed = "0" * 64

    deleted = delete_unreferenced(store, [reused, gone, already_removed], now=NOW)

    assert deleted == 1
    assert list(store.digests()) == [reused]


def test_a_staged_upload_is_not_pruned_while_it_waits_and_is_when_it_has_expired(
    db_session: Session, tmp_path: Path
) -> None:
    store = BlobStore(tmp_path)
    staging = Staging(db_session, store, clock=lambda: NOW)
    db_session.add(User(id="u1", login="u1", display_name="u1", role=Role.USER, created_at=NOW))
    db_session.flush()
    upload = staging.stage_upload("u1", file_name="notes.md", data=b"Waiting for a preview.")
    digest = upload.content_hash
    old = NOW + UPLOAD_LIFETIME + timedelta(days=1)
    os.utime(tmp_path / digest[:2] / digest[2:], (NOW.timestamp(), NOW.timestamp()))

    assert unreferenced_blobs(db_session, store, now=old) == []

    Staging(db_session, store, clock=lambda: old).purge_expired()

    assert unreferenced_blobs(db_session, store, now=old) == [digest]
