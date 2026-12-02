"""Reading the article document without the editor.

The document is the editor's own JSON tree, described in
``docs/document-format.md``. Everything here is a pure function of that JSON:
no database, no clock. Every reader except :func:`validate` expects a document
that has passed it.
"""

from __future__ import annotations

from groundscribe.document.annotations import (
    Annotation,
    Piece,
    extract_annotations,
    extract_pieces,
    without_annotations,
)
from groundscribe.document.canonical import Document, canonical_bytes, parse
from groundscribe.document.errors import InvalidDocument
from groundscribe.document.text import (
    Block,
    blocks,
    empty_document,
    plain_text,
    sibling_runs,
    table_nodes,
    table_texts,
    title_of,
    word_count,
)
from groundscribe.document.validation import validate

__all__ = [
    "Annotation",
    "Block",
    "Document",
    "InvalidDocument",
    "Piece",
    "blocks",
    "canonical_bytes",
    "empty_document",
    "extract_annotations",
    "extract_pieces",
    "parse",
    "plain_text",
    "sibling_runs",
    "table_nodes",
    "table_texts",
    "title_of",
    "validate",
    "without_annotations",
    "word_count",
]
