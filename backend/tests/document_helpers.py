"""What the document tests share: the fixture documents and small builders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from groundscribe.document import Document

FIXTURES = Path(__file__).parent / "fixtures" / "documents"

#: Every fixture by file name: ``{"description", "document", "expected"}``.
#: The same files are the contract an implementation in another language is
#: held to, so the expectations in them are written by hand, not generated; but for
#: ``markdown``, which is what the web app's exporter writes for the document.
CASES: dict[str, dict[str, Any]] = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted(FIXTURES.glob("*.json"))
}


def fixture_document(name: str) -> Document:
    document: Document = CASES[name]["document"]
    return document


def block_id(number: int) -> str:
    """A valid block id that reads as a number: ``b000000007``."""
    return f"b{number:09d}"


def text(content: str, *marks: dict[str, Any]) -> dict[str, Any]:
    node: dict[str, Any] = {"type": "text", "text": content}
    if marks:
        node["marks"] = list(marks)
    return node


def claim(claim_id: str) -> dict[str, Any]:
    return {"type": "claim", "attrs": {"claimId": claim_id}}


def comment(comment_id: str) -> dict[str, Any]:
    return {"type": "comment", "attrs": {"commentId": comment_id}}


def paragraph(number: int, *content: str | dict[str, Any]) -> dict[str, Any]:
    """A paragraph with id ``block_id(number)``; a string is a plain text node."""
    node: dict[str, Any] = {"type": "paragraph", "attrs": {"id": block_id(number)}}
    if content:
        node["content"] = [text(part) if isinstance(part, str) else part for part in content]
    return node


def claimed(
    number: int, claim_id: str, sentence: str, *, before: str = "", after: str = "."
) -> dict[str, Any]:
    """A paragraph whose ``sentence`` is marked as claim ``claim_id``, between plain text."""
    parts: list[str | dict[str, Any]] = [text(sentence, claim(claim_id))]
    if before:
        parts.insert(0, before)
    if after:
        parts.append(after)
    return paragraph(number, *parts)


def heading(number: int, content: str, level: int = 1) -> dict[str, Any]:
    return {
        "type": "heading",
        "attrs": {"id": block_id(number), "level": level},
        "content": [text(content)],
    }


def table_id(number: int) -> str:
    """The id of table ``number``: ``table00003``."""
    return f"table{number:05d}"


def cell_id(number: int, row: int, column: int) -> str:
    """The id of the cell at ``row`` (0 is the header) and ``column`` of table ``number``."""
    return f"c{number:02d}r{row:03d}c{column:02d}"


def table(
    number: int,
    header: list[str],
    *rows: list[str],
    align: list[str | None] | None = None,
    origin: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A table with id ``table_id(number)``; each value is the text of one cell, ``""`` for none."""

    def content(value: str) -> list[dict[str, Any]]:
        return [text(value)] if value else []

    def row(place: int, kind: str, values: list[str]) -> dict[str, Any]:
        cells = [
            {
                "type": kind,
                "attrs": {"id": cell_id(number, place, column)},
                **({"content": content(value)} if value else {}),
            }
            for column, value in enumerate(values)
        ]
        return {"type": "tableRow", "content": cells}

    return {
        "type": "table",
        "attrs": {
            "id": table_id(number),
            "align": [None] * len(header) if align is None else align,
            "origin": origin,
        },
        "content": [
            row(0, "tableHeader", header),
            *(row(place, "tableCell", values) for place, values in enumerate(rows, start=1)),
        ],
    }


def origin_of(
    source_id: str, revision: int, columns: list[str], rows: list[int], index: int = 0
) -> dict[str, Any]:
    """The link of a table to its source, as the document stores it."""
    return {
        "sourceId": source_id,
        "sourceRevision": revision,
        "table": index,
        "columns": columns,
        "rows": rows,
    }


def doc(*blocks: dict[str, Any]) -> Document:
    return {"type": "doc", "content": list(blocks)}


__all__ = [
    "CASES",
    "FIXTURES",
    "block_id",
    "cell_id",
    "claim",
    "claimed",
    "comment",
    "doc",
    "fixture_document",
    "heading",
    "origin_of",
    "paragraph",
    "table",
    "table_id",
    "text",
]
