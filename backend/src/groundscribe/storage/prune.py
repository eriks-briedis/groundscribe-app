"""Finding and removing stored bytes that no snapshot refers to.

Bytes are content-addressed and may be shared, so nothing that deletes a
snapshot row deletes its blob: an autosave replaced in place and a deleted
project both leave theirs behind. This is the sweep that collects them. It is
run by a person (``groundscribe storage prune``), never automatically.

**A blob used recently is never removed**, referenced or not. A save writes its
bytes before the transaction that refers to them commits, so for a moment a
blob that is about to be needed looks exactly like one nobody wants. Putting
content that is already stored marks its blob as just used, which covers a
save that reuses old bytes.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.storage.blob_store import BlobStore

#: How long a blob is left alone after it was last written or put again. Far
#: longer than any transaction lasts.
GRACE = timedelta(hours=1)


def unreferenced_blobs(session: Session, blobs: BlobStore, *, now: datetime) -> list[str]:
    """The addresses of blobs no snapshot row names and nothing has used lately."""
    referenced = set(session.scalars(select(ArtifactSnapshot.content_hash).distinct()))
    return sorted(
        digest
        for digest in blobs.digests()
        if digest not in referenced and _is_idle(blobs, digest, now)
    )


def delete_unreferenced(blobs: BlobStore, digests: Iterable[str], *, now: datetime) -> int:
    """Delete ``digests`` from the store; how many were deleted.

    Each is checked once more first: one that was put again since it was found
    is about to be referred to, and stays.
    """
    deleted = 0
    for digest in digests:
        if _is_idle(blobs, digest, now):
            blobs.delete(digest)
            deleted += 1
    return deleted


def _is_idle(blobs: BlobStore, digest: str, now: datetime) -> bool:
    try:
        return blobs.last_used(digest) <= now - GRACE
    except KeyError:
        return False


__all__ = ["GRACE", "delete_unreferenced", "unreferenced_blobs"]
