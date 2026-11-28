"""The blob store: content is the address, and a blob is written once."""

from __future__ import annotations

import hashlib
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


def test_put_is_write_once_and_does_not_rewrite(tmp_path: Path) -> None:
    store = BlobStore(tmp_path)
    ref = store.put(b"immutable")
    blob_path = tmp_path / ref.location
    mtime_before = blob_path.stat().st_mtime_ns

    store.put(b"immutable")

    assert blob_path.stat().st_mtime_ns == mtime_before
