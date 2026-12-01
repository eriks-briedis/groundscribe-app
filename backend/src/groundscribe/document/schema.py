"""The document schema as data: which nodes and marks exist and where they go.

Mirrors ``docs/document-format.md``. The editor's schema is the source; a
change there is a change here and in the shared fixtures.
"""

from __future__ import annotations

#: The text blocks that stand wherever a block may.
PROSE_BLOCKS = frozenset({"paragraph", "heading", "codeBlock"})

#: The cells of a table. A cell holds inline text directly, with no paragraph around it.
TABLE_CELLS = frozenset({"tableHeader", "tableCell"})

#: The nodes that hold text. Each carries an ``id``; anchors point at them.
TEXT_BLOCKS = PROSE_BLOCKS | TABLE_CELLS

#: What a quotation or a list item may hold. A table stands at the top level only.
BLOCKS = PROSE_BLOCKS | {"blockquote", "bulletList", "orderedList", "horizontalRule"}

INLINE = frozenset({"text", "hardBreak"})

#: What each node may contain. An empty set is a leaf.
CHILDREN: dict[str, frozenset[str]] = {
    "doc": BLOCKS | {"table"},
    "paragraph": INLINE,
    "heading": frozenset({"text"}),
    "codeBlock": frozenset({"text"}),
    "blockquote": BLOCKS,
    "bulletList": frozenset({"listItem"}),
    "orderedList": frozenset({"listItem"}),
    "listItem": BLOCKS,
    "horizontalRule": frozenset(),
    "table": frozenset({"tableRow"}),
    "tableRow": TABLE_CELLS,
    "tableHeader": frozenset({"text"}),
    "tableCell": frozenset({"text"}),
    "hardBreak": frozenset(),
    "text": frozenset(),
}

#: Containers that are never empty.
NEEDS_CHILDREN = frozenset(
    {"doc", "blockquote", "bulletList", "orderedList", "listItem", "table", "tableRow"}
)

#: The attributes of each node that has any.
ATTRIBUTES: dict[str, frozenset[str]] = {
    "paragraph": frozenset({"id"}),
    "heading": frozenset({"id", "level"}),
    "codeBlock": frozenset({"id", "language"}),
    "orderedList": frozenset({"start"}),
    "table": frozenset({"id", "align", "origin"}),
    "tableHeader": frozenset({"id"}),
    "tableCell": frozenset({"id"}),
}

#: Attributes with a default, which a hand-written document may leave out.
OPTIONAL_ATTRIBUTES = frozenset({"language", "start", "align", "origin"})

#: What a column of a table may be aligned to; ``None`` is the reader's default.
ALIGNMENTS = frozenset({"left", "center", "right"})

#: The attributes of the link from a table to the source it was copied from.
ORIGIN_ATTRIBUTES = frozenset({"sourceId", "sourceRevision", "table", "columns", "rows"})

#: Each annotation mark and the one attribute it carries.
ANNOTATION_ATTRIBUTE: dict[str, str] = {"claim": "claimId", "comment": "commentId"}

#: The attribute of each mark that has one. The rest take none.
MARK_ATTRIBUTE: dict[str, str] = {"link": "href", **ANNOTATION_ATTRIBUTE}

MARKS = frozenset({"bold", "italic", "code", "link", "claim", "comment"})

#: Which marks the inline content of a text block may carry. Code keeps
#: annotations but no formatting; a cell takes every mark but a claim, which
#: marks a sentence and a cell holds a value.
MARKS_IN: dict[str, frozenset[str]] = {
    "paragraph": MARKS,
    "heading": MARKS,
    "codeBlock": frozenset(ANNOTATION_ATTRIBUTE),
    "tableHeader": MARKS - {"claim"},
    "tableCell": MARKS - {"claim"},
}

__all__ = [
    "ALIGNMENTS",
    "ANNOTATION_ATTRIBUTE",
    "ATTRIBUTES",
    "BLOCKS",
    "CHILDREN",
    "INLINE",
    "MARKS",
    "MARKS_IN",
    "MARK_ATTRIBUTE",
    "NEEDS_CHILDREN",
    "OPTIONAL_ATTRIBUTES",
    "ORIGIN_ATTRIBUTES",
    "PROSE_BLOCKS",
    "TABLE_CELLS",
    "TEXT_BLOCKS",
]
