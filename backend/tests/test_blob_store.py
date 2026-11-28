"""The blob store: content is the address, and a blob is written once."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from groundscribe.storage.blob_store import BlobStore


def test_put_returns_content_addressed_reference(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    content = b"the source segment text"

    ref = store.put(content)

    assert ref.content_hash == hashlib.sha256(content).hexdigest()
    assert ref.size == len(content)
    assert ref.content_hash in ref.location.replace("/", "")
    assert store.get(ref.content_hash) == content


def test_identical_content_dedupes_to_one_blob(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)

    first = store.put(b"repeated evidence passage")
    second = store.put(b"repeated evidence passage")

    assert first == second
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 1


def test_distinct_content_yields_distinct_blobs(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)

    a = store.put(b"claim A")
    b = store.put(b"claim B")

    assert a.content_hash != b.content_hash
    assert a.location != b.location


def test_tampering_is_detected_by_verify(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    ref = store.put(b"authoritative content")
    assert store.verify(ref.content_hash) is True

    (tmp_path / ref.location).write_bytes(b"tampered content")

    assert store.verify(ref.content_hash) is False


def test_get_missing_hash_raises(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        BlobStore(tmp_path).get("0" * 64)


def test_verify_unknown_hash_is_false(tmp_path: Path) -> None:
    assert BlobStore(tmp_path).verify("0" * 64) is False


def test_put_is_write_once_and_never_replaces_the_file(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    ref = store.put(b"immutable")
    blob_path = tmp_path / ref.location
    file_before = blob_path.stat().st_ino

    store.put(b"immutable")

    assert blob_path.stat().st_ino == file_before


def test_putting_content_again_marks_its_blob_as_just_used(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    ref = store.put(b"reused")
    long_ago = time.time() - 86_400
    os.utime(tmp_path / ref.location, (long_ago, long_ago))

    store.put(b"reused")

    assert store.last_used(ref.content_hash) > datetime.now(UTC) - timedelta(minutes=1)


def test_the_same_content_put_from_many_threads_at_once_is_stored_whole(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    content = os.urandom(4 * 1024 * 1024)
    start = threading.Barrier(16)

    def put() -> str:
        start.wait(timeout=10)
        return store.put(content).content_hash

    with ThreadPoolExecutor(max_workers=16) as pool:
        digests = {future.result() for future in [pool.submit(put) for _ in range(16)]}

    (digest,) = digests
    assert store.verify(digest)
    assert [path.name for path in tmp_path.rglob("*") if path.is_file()] == [digest[2:]]


def test_a_failed_write_leaves_no_file_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full_disk(_descriptor: int) -> None:
        raise OSError("no space left on device")

    monkeypatch.setattr(os, "fsync", full_disk)

    with pytest.raises(OSError, match="no space"):
        BlobStore(tmp_path).put(b"never stored")

    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


@pytest.mark.parametrize("digest", ["", "abc", "../../etc/passwd", "0" * 63, "0" * 65, "G" * 64])
def test_only_a_sha256_in_hex_is_an_address(tmp_path: Path, digest: str) -> None:
    store = BlobStore(tmp_path)

    with pytest.raises(ValueError, match="not a content address"):
        store.get(digest)
    with pytest.raises(ValueError, match="not a content address"):
        store.put_at(digest, b"bytes")


def test_the_store_lists_and_deletes_its_blobs(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    kept, dropped = store.put(b"kept").content_hash, store.put(b"dropped").content_hash
    (tmp_path / "notes.txt").write_text("not a blob", encoding="utf-8")

    assert set(store.digests()) == {kept, dropped}

    store.delete(dropped)
    store.delete(dropped)

    assert list(store.digests()) == [kept]


def test_a_blob_that_is_not_there_was_never_used(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        BlobStore(tmp_path).last_used("0" * 64)
