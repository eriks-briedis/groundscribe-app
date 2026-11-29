"""What makes two wordings of a claim the same.

Moving or reformatting text keeps a claim's judgement and changing its words
drops it, so the comparison ignores layout and nothing else: case and
punctuation are part of what a sentence says.
"""

from __future__ import annotations

import unicodedata

from groundscribe.storage.blob_store import content_hash


def normalise(text: str) -> str:
    """``text`` in Unicode NFC, every run of whitespace as one space, trimmed."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def claim_hash(text: str) -> str:
    """The hash of ``text`` as :func:`normalise` leaves it."""
    return content_hash(normalise(text).encode("utf-8"))


__all__ = ["claim_hash", "normalise"]
