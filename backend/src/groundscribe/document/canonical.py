"""One byte form per document, so equal documents hash and store alike."""

from __future__ import annotations

import json
from typing import Any

#: A document as parsed JSON: the root ``doc`` node.
Document = dict[str, Any]


def canonical_bytes(document: Document) -> bytes:
    """``document`` as UTF-8 JSON with sorted keys and no insignificant whitespace.

    Raises ``UnicodeEncodeError`` for text holding half of a surrogate pair,
    which JSON can carry and UTF-8 cannot.
    """
    text = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8")


def parse(content: bytes) -> Document:
    """The document stored as ``content``."""
    document: Document = json.loads(content)
    return document


__all__ = ["Document", "canonical_bytes", "parse"]
