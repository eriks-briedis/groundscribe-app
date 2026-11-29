"""A document checked and measured, ready to be stored.

Everything here is computed before a save touches the database, so the
transaction that follows only reads a row and writes a few.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.document import Document, canonical_bytes, title_of, validate, word_count
from groundscribe.storage.blob_store import content_hash


@dataclass(frozen=True)
class Prepared:
    """A valid document as it will be stored.

    ``etag`` is the hash of ``content``: two saves of the same document have
    the same etag, whatever order its JSON keys arrived in.
    """

    document: Document
    content: bytes
    etag: str
    title: str
    word_count: int


def prepare(document: object) -> Prepared:
    """Validate ``document`` and work out what a save needs to know about it.

    Raises :class:`~groundscribe.document.InvalidDocument`.
    """
    valid = validate(document)
    return measured(valid, canonical_bytes(valid))


def measured(document: Document, content: bytes) -> Prepared:
    """The same for a document already stored as ``content``."""
    return Prepared(
        document=document,
        content=content,
        etag=content_hash(content),
        title=title_of(document),
        word_count=word_count(document),
    )


__all__ = ["Prepared", "measured", "prepare"]
