"""Listing the claims and comments marked in a document.

A port of ``extractAnnotations`` in ``frontend/src/editor/anchors.ts``, which is
the reference: the two must agree on every document. The same fixture files in
``backend/tests/fixtures/documents`` are read by the backend tests and by a web
test (``frontend/src/editor/fixtures.test.ts``), which holds them to it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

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


@dataclass(frozen=True)
class Piece:
    """One unbroken stretch of an annotation: a block and a range of its plain text.

    Offsets are UTF-16 code units. Formatting does not break a piece; the end of
    a block, or text without the annotation, does.
    """

    block_id: str
    start: int
    end: int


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


def extract_pieces(document: Document, kind: str) -> dict[str, list[Piece]]:
    """Every piece of every annotation of ``kind`` (``claim`` or ``comment``), by id.

    Pieces are in document order. :func:`extract_annotations` places only the
    first piece of an annotation; a caller that needs all of them, such as one
    that edits a commented passage, reads them here.
    """
    attribute = ANNOTATION_ATTRIBUTE[kind]
    found: dict[str, list[Piece]] = {}
    for block, _depth in text_block_nodes(document):
        block_id = block["attrs"]["id"]
        offset = 0
        for node in block.get("content", ()):
            end = offset + utf16_length(inline_text(node))
            for mark in node.get("marks", ()):
                if mark["type"] == kind:
                    _extend(found.setdefault(mark["attrs"][attribute], []), block_id, offset, end)
            offset = end
    return found


def without_annotations(document: Document) -> Document:
    """A copy of the document with every claim and comment mark taken off.

    The text and the other marks stay as they are, and so do the ids of the blocks; text
    that the marks had split into several nodes is one again. For a document that is to
    start a new article: the claims and comments its marks named belong to the article it
    came from.
    """
    return _without_annotations(document)


def _without_annotations(node: dict[str, Any]) -> dict[str, Any]:
    copy = {key: value for key, value in node.items() if key not in ("content", "marks")}
    marks = [mark for mark in node.get("marks", ()) if mark["type"] not in ANNOTATION_ATTRIBUTE]
    if marks:
        copy["marks"] = marks
    if "content" in node:
        merged: list[dict[str, Any]] = []
        for child in map(_without_annotations, node["content"]):
            last = merged[-1] if merged else None
            if (
                last is not None
                and last["type"] == child["type"] == "text"
                and last.get("marks") == child.get("marks")
            ):
                last["text"] += child["text"]
            else:
                merged.append(child)
        copy["content"] = merged
    return copy


def _extend(pieces: list[Piece], block_id: str, start: int, end: int) -> None:
    """Add the stretch to ``pieces``, joined to the last piece when it continues it."""
    last = pieces[-1] if pieces else None
    if last is not None and last.block_id == block_id and last.end == start:
        pieces[-1] = replace(last, end=end)
    else:
        pieces.append(Piece(block_id, start, end))


__all__ = [
    "Annotation",
    "Piece",
    "extract_annotations",
    "extract_pieces",
    "without_annotations",
]
