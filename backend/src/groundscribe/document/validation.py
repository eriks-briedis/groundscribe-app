"""Structural validation: is this JSON a document the editor could have made?

Strict on purpose. A node or mark type the schema does not know is refused
rather than stored, because nothing downstream (the editor, export, claim
checking) would know what to do with it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from groundscribe.document.canonical import Document, canonical_bytes
from groundscribe.document.errors import InvalidDocument
from groundscribe.document.schema import (
    ALIGNMENTS,
    ATTRIBUTES,
    CHILDREN,
    INLINE,
    MARK_ATTRIBUTE,
    MARKS,
    MARKS_IN,
    NEEDS_CHILDREN,
    OPTIONAL_ATTRIBUTES,
    ORIGIN_ATTRIBUTES,
)

#: The largest document accepted, as canonical JSON. Far above a long article.
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024

#: How deep nodes may nest. Each level of a nested list costs two.
MAX_DEPTH = 100

#: The most columns, and the most data rows below the header, of a table.
MAX_TABLE_COLUMNS = 12
MAX_TABLE_ROWS = 100

_BLOCK_ID = re.compile(r"[a-z0-9]{10}")
_ALLOWED_SCHEME = re.compile(r"(?:https?://|mailto:)", re.IGNORECASE)
# Written out, not as ``\s``: Python's ``\s`` and JavaScript's differ (U+0085,
# for one), and the editor and the server must refuse the same addresses. The
# first row is what JavaScript's ``\s`` matches; the second is every C0 and C1
# control character.
_FORBIDDEN_IN_HREF = re.compile(
    r"[ \t\x0b\x0c\n\r\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
    r"\x00-\x1f\x7f-\x9f]"
)


def is_allowed_href(href: str) -> bool:
    """Whether a link may lead to ``href``: the web or a mail client, nothing else."""
    return bool(_ALLOWED_SCHEME.match(href)) and not _FORBIDDEN_IN_HREF.search(href)


def _is_integer(value: object) -> bool:
    return type(value) is int


def _is_alignment(value: object) -> bool:
    """A table's ``align``: ``left``, ``center``, ``right`` or ``None`` for each column."""
    return isinstance(value, list) and all(
        item is None or (isinstance(item, str) and item in ALIGNMENTS) for item in value
    )


def _is_origin(value: object) -> bool:
    """The link of a table to its source, or nothing for a table made by hand."""
    if value is None:
        return True
    if not isinstance(value, dict) or value.keys() != ORIGIN_ATTRIBUTES:
        return False
    return (
        isinstance(value["sourceId"], str)
        and value["sourceId"] != ""
        and _is_integer(value["sourceRevision"])
        and value["sourceRevision"] >= 1
        and _is_integer(value["table"])
        and value["table"] >= 0
        and isinstance(value["columns"], list)
        and all(isinstance(name, str) for name in value["columns"])
        and isinstance(value["rows"], list)
        and all(_is_integer(row) and row >= 1 for row in value["rows"])
    )


#: Each node attribute: the test a value must pass, and what breaking it is called.
_ATTRIBUTE_RULES: dict[str, tuple[Callable[[object], bool], str]] = {
    "id": (
        lambda value: isinstance(value, str) and _BLOCK_ID.fullmatch(value) is not None,
        "an id that is not ten characters from a-z and 0-9",
    ),
    "level": (
        lambda value: _is_integer(value) and value in (1, 2, 3),
        "a heading level other than 1, 2 or 3",
    ),
    "language": (
        lambda value: value is None or isinstance(value, str),
        "a code language that is neither text nor empty",
    ),
    "start": (_is_integer, "a list start that is not a whole number"),
    "align": (
        _is_alignment,
        "a table alignment that is not left, center, right or empty for each column",
    ),
    "origin": (_is_origin, "a table whose link to its source is malformed"),
}


def validate(document: object) -> Document:
    """``document``, now known to fit the schema and the limits.

    Raises :class:`InvalidDocument` otherwise.
    """
    _Checker().node(document, "doc", frozenset({"doc"}), frozenset(), depth=0)
    assert isinstance(document, dict)  # the walk refuses anything else
    try:
        size = len(canonical_bytes(document))
    except UnicodeEncodeError:
        raise InvalidDocument(
            "The article contains a broken character, half of a surrogate pair, "
            "which cannot be saved (doc)."
        ) from None
    if size > MAX_DOCUMENT_BYTES:
        raise InvalidDocument(
            f"The article is too large to save: {size} bytes, and the limit is "
            f"{MAX_DOCUMENT_BYTES} (doc)."
        )
    return document


class _Checker:
    """One walk over a document, remembering the block ids it has seen."""

    def __init__(self) -> None:
        self._ids: set[str] = set()

    def node(
        self,
        node: object,
        where: str,
        allowed: frozenset[str],
        marks: frozenset[str],
        *,
        depth: int,
    ) -> str:
        """Check ``node`` and everything under it; return its type."""
        if not isinstance(node, dict):
            raise InvalidDocument(
                f"The article contains something that is neither a block nor a piece of text "
                f"({where})."
            )
        kind = node.get("type")
        if not isinstance(kind, str) or kind not in CHILDREN:
            raise InvalidDocument(
                f"The article contains a kind of content the editor does not have, "
                f"{_shown(kind)} ({where})."
            )
        if kind not in allowed:
            raise InvalidDocument(
                f"The article has a {kind} in a place where the editor does not allow one "
                f"({where})."
            )
        if depth > MAX_DEPTH:
            # The root, not the place: at this depth the path is longer than the message.
            raise InvalidDocument(
                f"The article is nested more than {MAX_DEPTH} levels deep, which is more than "
                "can be saved (doc)."
            )
        _refuse_unknown_keys(node, _node_keys(kind), f"a {kind}", where)
        if kind in ATTRIBUTES:
            self._attributes(kind, node.get("attrs"), where)
        if kind == "text":
            _text(node.get("text"), where)
        if kind in INLINE:
            _marks(node.get("marks"), marks, where)
        self._content(kind, node.get("content"), where, depth)
        if kind == "table":
            _table_shape(node, where)
        return kind

    def _attributes(self, kind: str, attrs: object, where: str) -> None:
        expected = ATTRIBUTES[kind]
        if attrs is None:
            attrs = {}
        if not isinstance(attrs, dict):
            raise InvalidDocument(
                f"The article contains a {kind} whose attributes are malformed ({where})."
            )
        _refuse_unknown_keys(attrs, expected, f"a {kind}", where)
        missing = sorted(expected - OPTIONAL_ATTRIBUTES - attrs.keys())
        if missing:
            raise InvalidDocument(
                f"The article contains a {kind} without its {missing[0]} ({where})."
            )
        for name, value in attrs.items():
            passes, broken = _ATTRIBUTE_RULES[name]
            if not passes(value):
                raise InvalidDocument(f"The article contains {broken} ({where}).")
        if "id" in attrs:
            if attrs["id"] in self._ids:
                raise InvalidDocument(
                    f"The article contains two blocks with the same id, {attrs['id']} ({where})."
                )
            self._ids.add(attrs["id"])

    def _content(self, kind: str, content: object, where: str, depth: int) -> None:
        if content is None:
            content = []
        if not isinstance(content, list):
            raise InvalidDocument(
                f"The article contains a {kind} whose content is malformed ({where})."
            )
        if kind in NEEDS_CHILDREN and not content:
            raise InvalidDocument(
                f"The article contains a {kind} with nothing in it, which cannot be saved "
                f"({where})."
            )
        marks = MARKS_IN.get(kind, frozenset())
        kinds = [
            self.node(child, f"{where}.content[{index}]", CHILDREN[kind], marks, depth=depth + 1)
            for index, child in enumerate(content)
        ]
        if kind == "listItem" and kinds[0] != "paragraph":
            raise InvalidDocument(
                f"The article contains a list item that does not start with a paragraph ({where})."
            )


def _table_shape(table: dict[str, Any], where: str) -> None:
    """Check what the walk of the table's nodes cannot: its header row, its width and its size.

    Every row holds at least one cell and every cell is a header or a cell, which the walk has
    checked.
    """
    rows: list[dict[str, Any]] = table["content"]
    if any(cell["type"] != "tableHeader" for cell in rows[0]["content"]) or any(
        cell["type"] != "tableCell" for row in rows[1:] for cell in row["content"]
    ):
        raise InvalidDocument(
            f"The article contains a table whose first row is not its only header row ({where})."
        )
    width = len(rows[0]["content"])
    if any(len(row["content"]) != width for row in rows):
        raise InvalidDocument(
            f"The article contains a table whose rows do not all have the same number of cells "
            f"({where})."
        )
    if width > MAX_TABLE_COLUMNS:
        raise InvalidDocument(
            f"The article contains a table with {width} columns, and a table can have "
            f"up to {MAX_TABLE_COLUMNS} ({where})."
        )
    if len(rows) - 1 > MAX_TABLE_ROWS:
        raise InvalidDocument(
            f"The article contains a table with {len(rows) - 1} rows below its header, and a "
            f"table can have up to {MAX_TABLE_ROWS} ({where})."
        )
    attrs = table.get("attrs") or {}
    align, origin = attrs.get("align"), attrs.get("origin")
    if align is not None and len(align) != width:
        raise InvalidDocument(
            f"The article contains a table whose alignment does not name each of its columns "
            f"({where})."
        )
    if origin is not None and (
        len(origin["columns"]) != width or len(origin["rows"]) != len(rows) - 1
    ):
        raise InvalidDocument(
            f"The article contains a table whose link to its source does not name each of its "
            f"columns and rows ({where})."
        )


def _node_keys(kind: str) -> frozenset[str]:
    keys = {"type"}
    if kind in ATTRIBUTES:
        keys.add("attrs")
    if CHILDREN[kind]:
        keys.add("content")
    if kind == "text":
        keys.add("text")
    if kind in INLINE:
        keys.add("marks")
    return frozenset(keys)


def _refuse_unknown_keys(
    found: dict[object, object], known: frozenset[str], subject: str, where: str
) -> None:
    for key in found:
        if key not in known:
            raise InvalidDocument(
                f"The article contains {subject} with an unknown setting, {_shown(key)} ({where})."
            )


def _text(text: object, where: str) -> None:
    if not isinstance(text, str) or text == "":
        raise InvalidDocument(
            f"The article contains a piece of text that is empty or not text ({where})."
        )


def _marks(marks: object, allowed: frozenset[str], where: str) -> None:
    if marks is None:
        return
    if not isinstance(marks, list):
        raise InvalidDocument(f"The article contains text whose formatting is malformed ({where}).")
    seen: set[tuple[str, str | None]] = set()
    for mark in marks:
        kind, value = _mark(mark, allowed, where)
        # Comments may overlap; every other mark is on a piece of text once.
        key = (kind, value if kind == "comment" else None)
        if key in seen:
            raise InvalidDocument(
                f"The article contains text with {kind} formatting applied twice ({where})."
            )
        seen.add(key)


def _mark(mark: object, allowed: frozenset[str], where: str) -> tuple[str, str | None]:
    """Check one mark; return its type and the value of its attribute, if it has one."""
    if not isinstance(mark, dict):
        raise InvalidDocument(f"The article contains text whose formatting is malformed ({where}).")
    kind = mark.get("type")
    if not isinstance(kind, str) or kind not in MARKS:
        raise InvalidDocument(
            f"The article contains a kind of formatting the editor does not have, "
            f"{_shown(kind)} ({where})."
        )
    if kind not in allowed:
        raise InvalidDocument(
            f"The article has {kind} formatting in a place where the editor does not allow it "
            f"({where})."
        )
    _refuse_unknown_keys(mark, frozenset({"type", "attrs"}), f"{kind} formatting", where)
    attrs = mark.get("attrs")
    attribute = MARK_ATTRIBUTE.get(kind)
    if attribute is None:
        if attrs not in (None, {}):
            raise InvalidDocument(
                f"The article contains {kind} formatting with settings it does not take ({where})."
            )
        return kind, None
    if not isinstance(attrs, dict) or attrs.keys() != {attribute}:
        raise InvalidDocument(
            f"The article contains {kind} formatting that needs exactly one setting, "
            f"{attribute} ({where})."
        )
    value = attrs[attribute]
    if not isinstance(value, str) or value == "":
        raise InvalidDocument(
            f"The article contains {kind} formatting with an empty or malformed {attribute} "
            f"({where})."
        )
    if kind == "link" and not is_allowed_href(value):
        raise InvalidDocument(
            "The article contains a link that cannot be saved: an address must start with "
            f"http://, https:// or mailto: and have no spaces or control characters ({where})."
        )
    return kind, value


def _shown(value: object) -> str:
    """``value`` for a message: quoted and cut short, since the client chose it."""
    return repr(value)[:40] if isinstance(value, str) else f"a value of type {type(value).__name__}"


__all__ = [
    "MAX_DEPTH",
    "MAX_DOCUMENT_BYTES",
    "MAX_TABLE_COLUMNS",
    "MAX_TABLE_ROWS",
    "is_allowed_href",
    "validate",
]
