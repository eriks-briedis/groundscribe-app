"""The text of a document: its blocks, their plain text, a title and a word count.

The plain text of a block is defined by the editor (``docs/document-format.md``,
*Plain text of a block*): its text nodes in order, each hard break as one
``\\n``, marks contributing nothing. Anchors and annotations count offsets in
that text.
"""

from __future__ import annotations

import secrets
import string
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from groundscribe.document.canonical import Document
from groundscribe.document.schema import TEXT_BLOCKS

UNTITLED = "Untitled"

#: How much of the opening text stands in for a title when there is no heading.
TITLE_FROM_TEXT_CHARS = 80

#: The longest title taken from a heading.
TITLE_MAX_CHARS = 200

BLOCK_ID_LENGTH = 10
_BLOCK_ID_ALPHABET = string.ascii_lowercase + string.digits


@dataclass(frozen=True)
class Block:
    """One text block: a paragraph, a heading or a code block.

    ``depth`` is the number of containers (quotations, lists, list items)
    around it: 0 at the top level of the document.
    """

    id: str
    type: str
    text: str
    depth: int


def inline_text(node: dict[str, Any]) -> str:
    """What one inline node adds to its block's plain text."""
    return str(node["text"]) if node["type"] == "text" else "\n"


def block_text(node: dict[str, Any]) -> str:
    """The plain text of a text-block node."""
    return "".join(inline_text(child) for child in node.get("content", ()))


def text_block_nodes(node: dict[str, Any], depth: int = -1) -> Iterator[tuple[dict[str, Any], int]]:
    """Every text-block node under ``node`` in document order, with its depth."""
    if node["type"] in TEXT_BLOCKS:
        yield node, depth
        return
    for child in node.get("content", ()):
        yield from text_block_nodes(child, depth + 1)


def blocks(document: Document) -> list[Block]:
    """The document's text blocks, in order."""
    return [
        Block(id=node["attrs"]["id"], type=node["type"], text=block_text(node), depth=depth)
        for node, depth in text_block_nodes(document)
    ]


def plain_text(document: Document) -> str:
    """The whole text, blocks separated by a blank line."""
    return "\n\n".join(block.text for block in blocks(document))


def count_words(text: str) -> int:
    """Runs of non-whitespace that hold a letter or digit; a lone dash is not a word."""
    return sum(1 for run in text.split() if any(character.isalnum() for character in run))


def word_count(document: Document) -> int:
    return sum(count_words(block.text) for block in blocks(document))


def title_of(document: Document) -> str:
    """The article's title: its first level-1 heading, else how its text begins."""
    opening = ""
    for node, _depth in text_block_nodes(document):
        text = " ".join(block_text(node).split())
        if not text:
            continue
        if node["type"] == "heading" and node["attrs"]["level"] == 1:
            return _shortened(text, TITLE_MAX_CHARS)
        opening = opening or text
    return _shortened(opening, TITLE_FROM_TEXT_CHARS) if opening else UNTITLED


def _shortened(text: str, limit: int) -> str:
    """``text`` in at most ``limit`` characters, cut between words where it can be."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    whole_words, space, _ = cut.rpartition(" ")
    return (whole_words if space else cut) + "…"


def new_block_id() -> str:
    """A block id as the editor makes them: ten random characters from a-z0-9."""
    return "".join(secrets.choice(_BLOCK_ID_ALPHABET) for _ in range(BLOCK_ID_LENGTH))


def empty_document() -> Document:
    """A new article: one empty paragraph."""
    return {"type": "doc", "content": [{"type": "paragraph", "attrs": {"id": new_block_id()}}]}


__all__ = [
    "BLOCK_ID_LENGTH",
    "TITLE_FROM_TEXT_CHARS",
    "TITLE_MAX_CHARS",
    "UNTITLED",
    "Block",
    "block_text",
    "blocks",
    "count_words",
    "empty_document",
    "inline_text",
    "new_block_id",
    "plain_text",
    "text_block_nodes",
    "title_of",
    "word_count",
]
