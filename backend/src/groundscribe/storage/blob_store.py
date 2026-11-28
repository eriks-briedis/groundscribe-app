"""Filesystem-backed content-addressed blob store.

Content is the identity: a blob's address is the sha256 of its bytes, so the same
input is stored exactly once and merely referenced again.

The interface is deliberately small so another backend can replace it without
touching callers. The hash is fanned out into a two-character subdirectory to
avoid one directory holding every blob.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

#: A content address: a SHA-256, in lower-case hex.
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class BlobRef:
    """A content-addressed reference to stored bytes.

    Frozen: a reference, once handed out, describes an immutable blob. The
    ``location`` is relative to the store root so references stay portable if the
    root moves.
    """

    content_hash: str
    location: str
    size: int


def content_hash(content: bytes) -> str:
    """The content address of ``content``: its sha256, hex-encoded.

    Public so anything addressed the same way without being a blob of its own
    uses the same function: two hash functions for one system's content
    addresses would make those references silently incomparable.
    """
    return hashlib.sha256(content).hexdigest()


class BlobStorage(Protocol):
    """What a snapshot store needs of the bytes underneath it.

    A protocol so the encrypting store is substitutable without inheriting from
    the filesystem one: it *wraps* a blob store rather than being a kind of one.
    """

    def put(self, content: bytes) -> BlobRef: ...

    def get(self, digest: str) -> bytes: ...

    def verify(self, digest: str) -> bool: ...


def _location_for(digest: str) -> str:
    """Where the blob for ``digest`` lives under the root.

    Refuses anything that is not a content address: the digest becomes a path,
    and a caller-supplied string that is not one must never choose a file.
    """
    if not _DIGEST.match(digest):
        raise ValueError(f"{digest!r} is not a content address")
    return f"{digest[:2]}/{digest[2:]}"


class BlobStore:
    """Write-once, deduplicating, content-addressed store over a directory."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)

    def put(self, content: bytes) -> BlobRef:
        """Store ``content`` and return its reference.

        Write-once and idempotent: if a blob with the same hash already exists it
        is left byte-for-byte untouched (identical content is, by construction,
        already there), so repeated puts dedup to a single blob.
        """
        return self.put_at(content_hash(content), content)

    def put_at(self, digest: str, payload: bytes) -> BlobRef:
        """Store ``payload`` under an address computed by the caller.

        The one case where address and bytes come apart is encryption at rest:
        the address must stay the hash of the plaintext, while the bytes on disk
        are its ciphertext.

        Ordinary callers use :meth:`put`, which computes the address from the
        content and cannot get the two out of step.
        """
        location = _location_for(digest)
        path = self._root / location
        if path.exists():
            # Marked as just used, so pruning leaves alone a blob that a
            # transaction still open is about to refer to again.
            os.utime(path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_whole(path, payload)
        return BlobRef(content_hash=digest, location=location, size=len(payload))

    def get(self, digest: str) -> bytes:
        """Return the bytes stored under ``digest``; ``KeyError`` if absent."""
        path = self._root / _location_for(digest)
        if not path.exists():
            raise KeyError(digest)
        return path.read_bytes()

    def digests(self) -> Iterator[str]:
        """The address of every blob in the store, in no particular order."""
        for path in self._root.glob("??/*"):
            digest = path.parent.name + path.name
            if _DIGEST.match(digest):
                yield digest

    def last_used(self, digest: str) -> datetime:
        """When the blob was last written or put again; ``KeyError`` if absent."""
        try:
            modified = (self._root / _location_for(digest)).stat().st_mtime
        except FileNotFoundError:
            raise KeyError(digest) from None
        return datetime.fromtimestamp(modified, tz=UTC)

    def delete(self, digest: str) -> None:
        """Remove the blob under ``digest``, if it is there.

        Nothing in the store knows who refers to a blob; the caller does (see
        :mod:`groundscribe.storage.prune`).
        """
        (self._root / _location_for(digest)).unlink(missing_ok=True)

    def verify(self, digest: str) -> bool:
        """True iff the stored bytes still hash to ``digest``.

        Detects accidental or malicious on-disk tampering: the recomputed hash of
        a mutated blob no longer matches the address it is stored under.
        """
        try:
            stored = self.get(digest)
        except KeyError:
            return False
        return content_hash(stored) == digest


def _write_whole(path: Path, payload: bytes) -> None:
    """Put ``payload`` at ``path`` so that the file is there complete or not at all.

    Written to a temporary file of this call's own, flushed to disk, then moved
    into place. One temporary name shared by every writer of the same content
    would let two of them write over each other and let the first rename expose
    what the second had only half written.
    """
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)
        raise


__all__ = ["BlobRef", "BlobStorage", "BlobStore", "content_hash"]
