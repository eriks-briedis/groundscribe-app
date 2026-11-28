"""Structural validation: is this JSON a document the editor could have made?

Strict on purpose. A node or mark type the schema does not know is refused
rather than stored, because nothing downstream (the editor, export, claim
checking) would know what to do with it.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from groundscribe.document.canonical import Document, canonical_bytes
from groundscribe.document.errors import InvalidDocument
from groundscribe.document.schema import (
    ATTRIBUTES,
    CHILDREN,
    INLINE,
    MARK_ATTRIBUTE,
    MARKS,
    MARKS_IN,
    NEEDS_CHILDREN,
    OPTIONAL_ATTRIBUTES,
)

#: The largest document accepted, as canonical JSON. Far above a long article.
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024

#: How deep nodes may nest. Each level of a nested list costs two.
MAX_DEPTH = 100

_BLOCK_ID = re.compile(r"[a-z0-9]{10}")
_ALLOWED_SCHEME = re.compile(r"(?:https?://|mailto:)", re.IGNORECASE)
# Whitespace as JavaScript's ``\s`` counts it, plus control characters.
_FORBIDDEN_IN_HREF = re.compile(r"[\s﻿\u0000-\u001f\u007f]")


def is_allowed_href(href: str) -> bool:
    """Whether a link may lead to ``href``: the web or a mail client, nothing else."""
    return bool(_ALLOWED_SCHEME.match(href)) and not _FORBIDDEN_IN_HREF.search(href)


def _is_integer(value: object) -> bool:
    return type(value) is int


#: Each node attribute: the test a value must pass, and the rule in words.
_ATTRIBUTE_RULES: dict[str, tuple[Callable[[object], bool], str]] = {
    "id": (
        lambda value: isinstance(value, str) and _BLOCK_ID.fullmatch(value) is not None,
        "id must be ten characters from a-z and 0-9",
    ),
    "level": (lambda value: _is_integer(value) and value in (1, 2, 3), "level must be 1, 2 or 3"),
    "language": (
        lambda value: value is None or isinstance(value, str),
        "language must be a string or null",
    ),
    "start": (_is_integer, "start must be an integer"),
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
            "The document contains half of a surrogate pair, which cannot be stored."
        ) from None
    if size > MAX_DOCUMENT_BYTES:
        raise InvalidDocument(
            f"The document is too large: {size} bytes, and the limit is {MAX_DOCUMENT_BYTES}."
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
            raise InvalidDocument(f"{where}: a node must be an object.")
        kind = node.get("type")
        if not isinstance(kind, str) or kind not in CHILDREN:
            raise InvalidDocument(f"{where}: unknown node type {_shown(kind)}.")
        if kind not in allowed:
            raise InvalidDocument(f"{where}: a {kind} is not allowed here.")
        if depth > MAX_DEPTH:
            # Without the place: at this depth its path is longer than the message.
            raise InvalidDocument(f"The document is nested more than {MAX_DEPTH} levels deep.")
        _refuse_unknown_keys(node, _node_keys(kind), f"{where}: a {kind}")
        if kind in ATTRIBUTES:
            self._attributes(kind, node.get("attrs"), where)
        if kind == "text":
            _text(node.get("text"), where)
        if kind in INLINE:
            _marks(node.get("marks"), marks, where)
        self._content(kind, node.get("content"), where, depth)
        return kind

    def _attributes(self, kind: str, attrs: object, where: str) -> None:
        expected = ATTRIBUTES[kind]
        if attrs is None:
            attrs = {}
        if not isinstance(attrs, dict):
            raise InvalidDocument(f"{where}: attrs must be an object.")
        _refuse_unknown_keys(attrs, expected, f"{where}: the attrs of a {kind}")
        missing = sorted(expected - OPTIONAL_ATTRIBUTES - attrs.keys())
        if missing:
            raise InvalidDocument(f"{where}: a {kind} needs the attribute {missing[0]}.")
        for name, value in attrs.items():
            passes, rule = _ATTRIBUTE_RULES[name]
            if not passes(value):
                raise InvalidDocument(f"{where}: {rule}.")
        if "id" in attrs:
            if attrs["id"] in self._ids:
                raise InvalidDocument(f"{where}: the id {attrs['id']} is used by an earlier block.")
            self._ids.add(attrs["id"])

    def _content(self, kind: str, content: object, where: str, depth: int) -> None:
        if content is None:
            content = []
        if not isinstance(content, list):
            raise InvalidDocument(f"{where}: content must be a list.")
        if kind in NEEDS_CHILDREN and not content:
            raise InvalidDocument(f"{where}: a {kind} cannot be empty.")
        marks = MARKS_IN.get(kind, frozenset())
        kinds = [
            self.node(child, f"{where}.content[{index}]", CHILDREN[kind], marks, depth=depth + 1)
            for index, child in enumerate(content)
        ]
        if kind == "listItem" and kinds[0] != "paragraph":
            raise InvalidDocument(f"{where}: a listItem must start with a paragraph.")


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


def _refuse_unknown_keys(found: dict[object, object], known: frozenset[str], what: str) -> None:
    for key in found:
        if key not in known:
            raise InvalidDocument(f"{what} has no {_shown(key)}.")


def _text(text: object, where: str) -> None:
    if not isinstance(text, str) or text == "":
        raise InvalidDocument(f"{where}: text must be a string that is not empty.")


def _marks(marks: object, allowed: frozenset[str], where: str) -> None:
    if marks is None:
        return
    if not isinstance(marks, list):
        raise InvalidDocument(f"{where}: marks must be a list.")
    seen: set[tuple[str, str | None]] = set()
    for mark in marks:
        kind, value = _mark(mark, allowed, where)
        # Comments may overlap; every other mark is on a piece of text once.
        key = (kind, value if kind == "comment" else None)
        if key in seen:
            raise InvalidDocument(f"{where}: the mark {kind} is repeated.")
        seen.add(key)


def _mark(mark: object, allowed: frozenset[str], where: str) -> tuple[str, str | None]:
    """Check one mark; return its type and the value of its attribute, if it has one."""
    if not isinstance(mark, dict):
        raise InvalidDocument(f"{where}: a mark must be an object.")
    kind = mark.get("type")
    if not isinstance(kind, str) or kind not in MARKS:
        raise InvalidDocument(f"{where}: unknown mark type {_shown(kind)}.")
    if kind not in allowed:
        raise InvalidDocument(f"{where}: the mark {kind} is not allowed here.")
    _refuse_unknown_keys(mark, frozenset({"type", "attrs"}), f"{where}: the mark {kind}")
    attrs = mark.get("attrs")
    attribute = MARK_ATTRIBUTE.get(kind)
    if attribute is None:
        if attrs not in (None, {}):
            raise InvalidDocument(f"{where}: the mark {kind} takes no attrs.")
        return kind, None
    if not isinstance(attrs, dict) or attrs.keys() != {attribute}:
        raise InvalidDocument(f"{where}: the mark {kind} needs exactly the attribute {attribute}.")
    value = attrs[attribute]
    if not isinstance(value, str) or value == "":
        raise InvalidDocument(f"{where}: {attribute} must be a string that is not empty.")
    if kind == "link" and not is_allowed_href(value):
        raise InvalidDocument(
            f"{where}: a link must be an http, https or mailto address without whitespace."
        )
    return kind, value


def _shown(value: object) -> str:
    """``value`` for a message: quoted and cut short, since the client chose it."""
    return repr(value)[:40] if isinstance(value, str) else f"of type {type(value).__name__}"


__all__ = ["MAX_DEPTH", "MAX_DOCUMENT_BYTES", "is_allowed_href", "validate"]
