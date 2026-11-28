"""Listing the claims and comments marked in a document.

A port of ``extractAnnotations`` in ``frontend/src/editor/anchors.ts``, which is
the reference: the two must agree on every document. The same fixture files in
``backend/tests/fixtures/documents`` are read by the backend tests and by a web
test (``frontend/src/editor/fixtures.test.ts``), which holds them to it.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.document.canonical import Document
from groundscribe.document.schema import ANNOTATION_ATTRIBUTE
from groundscribe.document.text import inline_text, text_block_nodes
from groundscribe.document.utf16 import utf16_length


@dataclass(frozen=True)
class Annotation:
    """One claim or comment, however many pieces formatting split it into.

    ``block_id``, ``start`` and ``end`` place its first unbroken piece, in
    UTF-16 code units of that block's plain text. ``text`` is every piece,
    joined in document order.
    """

    id: str
    kind: str
    block_id: str
    start: int
    end: int
    text: str


@dataclass
class _Open:
    block_id: str
    start: int
    end: int
    text: str
    #: Where the first piece can still grow (block number, offset), or ``None``
    #: once something interrupted it.
    grows_at: tuple[int, int] | None


def extract_annotations(document: Document) -> list[Annotation]:
    """Every annotation in the document, in order of first appearance."""
    found: dict[tuple[str, str], _Open] = {}
    for number, (block, _depth) in enumerate(text_block_nodes(document)):
        offset = 0
        for node in block.get("content", ()):
            text = inline_text(node)
            end = offset + utf16_length(text)
            for mark in node.get("marks", ()):
                attribute = ANNOTATION_ATTRIBUTE.get(mark["type"])
                if attribute is None:
                    continue
                key = (mark["type"], mark["attrs"][attribute])
                known = found.get(key)
                if known is None:
                    found[key] = _Open(block["attrs"]["id"], offset, end, text, (number, end))
                    continue
                known.text += text
                if known.grows_at == (number, offset):
                    known.end = end
                    known.grows_at = (number, end)
                else:
                    known.grows_at = None
            offset = end
    return [
        Annotation(
            id=annotation_id,
            kind=kind,
            block_id=piece.block_id,
            start=piece.start,
            end=piece.end,
            text=piece.text,
        )
        for (kind, annotation_id), piece in found.items()
    ]


__all__ = ["Annotation", "extract_annotations"]
