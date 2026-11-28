"""The document schema as data: which nodes and marks exist and where they go.

Mirrors ``docs/document-format.md``. The editor's schema is the source; a
change there is a change here and in the shared fixtures.
"""

from __future__ import annotations

#: The nodes that hold text. Each carries an ``id``; anchors point at them.
TEXT_BLOCKS = frozenset({"paragraph", "heading", "codeBlock"})

BLOCKS = TEXT_BLOCKS | {"blockquote", "bulletList", "orderedList", "horizontalRule"}

INLINE = frozenset({"text", "hardBreak"})

#: What each node may contain. An empty set is a leaf.
CHILDREN: dict[str, frozenset[str]] = {
    "doc": BLOCKS,
    "paragraph": INLINE,
    "heading": frozenset({"text"}),
    "codeBlock": frozenset({"text"}),
    "blockquote": BLOCKS,
    "bulletList": frozenset({"listItem"}),
    "orderedList": frozenset({"listItem"}),
    "listItem": BLOCKS,
    "horizontalRule": frozenset(),
    "hardBreak": frozenset(),
    "text": frozenset(),
}

#: Containers that are never empty.
NEEDS_CHILDREN = frozenset({"doc", "blockquote", "bulletList", "orderedList", "listItem"})

#: The attributes of each node that has any.
ATTRIBUTES: dict[str, frozenset[str]] = {
    "paragraph": frozenset({"id"}),
    "heading": frozenset({"id", "level"}),
    "codeBlock": frozenset({"id", "language"}),
    "orderedList": frozenset({"start"}),
}

#: Attributes with a default, which a hand-written document may leave out.
OPTIONAL_ATTRIBUTES = frozenset({"language", "start"})

#: Each annotation mark and the one attribute it carries.
ANNOTATION_ATTRIBUTE: dict[str, str] = {"claim": "claimId", "comment": "commentId"}

#: The attribute of each mark that has one. The rest take none.
MARK_ATTRIBUTE: dict[str, str] = {"link": "href", **ANNOTATION_ATTRIBUTE}

MARKS = frozenset({"bold", "italic", "code", "link", "claim", "comment"})

#: Which marks the inline content of a text block may carry. Code keeps
#: annotations but no formatting.
MARKS_IN: dict[str, frozenset[str]] = {
    "paragraph": MARKS,
    "heading": MARKS,
    "codeBlock": frozenset(ANNOTATION_ATTRIBUTE),
}

__all__ = [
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
    "TEXT_BLOCKS",
]
