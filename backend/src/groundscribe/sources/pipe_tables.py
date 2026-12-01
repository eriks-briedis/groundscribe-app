"""Pipe tables in Markdown text, read with plain code.

A pipe table is a header row, a delimiter row of the same number of cells, and the rows
that follow. It is looked for in the paragraphs of the text as the reader of Markdown
sources cuts it (:mod:`groundscribe.sources.segmenting`), so a table inside a fenced
code block, or in a quotation or a list, is not one. A cell is the text between two
pipes without the spaces around it, with ``\\|`` read as ``|``; a pipe at the start or the end
of a line is optional. A pipe with a backslash right before it stays in its cell, however
many backslashes come before that one: GFM would end the cell at ``a\\\\|b``, but the web
app's import reads it as this does, and an exported table writes a backslash before every
pipe, code included, so its cells read back as they were. A row with fewer cells than the
header is filled up with empty ones and a row with more is cut to the header's width. The
table ends at the first line without a pipe.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from groundscribe.sources.enums import SegmentKind
from groundscribe.sources.segmenting import split_blocks

_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
_DELIMITER_CELL = re.compile(r":?-+:?")


@dataclass(frozen=True)
class PipeTable:
    """A table as the Markdown wrote it: the nearest heading above it, if any, its header
    cells and its rows, each row as wide as the header."""

    heading: str | None
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def read_pipe_tables(text: str) -> list[PipeTable]:
    """The pipe tables of ``text``, whose line endings are already ``\\n``, in order."""
    heading: str | None = None
    tables: list[PipeTable] = []
    for block in split_blocks(text, markdown=True):
        lines = text[block.start : block.end].split("\n")
        if block.kind is SegmentKind.HEADING:
            heading = _heading_text(lines[0])
        elif block.kind is SegmentKind.PARAGRAPH:
            tables.extend(_tables_in(lines, heading))
    return tables


def _heading_text(line: str) -> str | None:
    """The words of an ATX heading line, or ``None`` if it has none.

    Cut with string operations, not a pattern: a line of thousands of spaces must not be
    read again from each of them.
    """
    body = line.lstrip(" ")
    if len(line) - len(body) > 3:
        return None
    rest = body.lstrip("#")
    if not 1 <= len(body) - len(rest) <= 6 or rest[:1] not in ("", " ", "\t"):
        return None
    words = rest.strip(" \t")
    unclosed = words.rstrip("#")
    # A closing run of ``#`` counts only after a space, or when it is all there is.
    if unclosed != words and unclosed[-1:] in ("", " ", "\t"):
        words = unclosed.rstrip(" \t")
    return words or None


def _tables_in(lines: list[str], heading: str | None) -> list[PipeTable]:
    tables: list[PipeTable] = []
    index = 0
    while index + 1 < len(lines):
        header = _cells(lines[index]) if _may_start_a_table(lines[index]) else None
        if not header or not _is_delimiter_row(lines[index + 1], len(header)):
            index += 1
            continue
        rows: list[tuple[str, ...]] = []
        index += 2
        while index < len(lines) and (cells := _cells(lines[index])) is not None:
            rows.append(_fitted(cells, len(header)))
            index += 1
        tables.append(PipeTable(heading, tuple(header), tuple(rows)))
    return tables


def _may_start_a_table(line: str) -> bool:
    """Not indented as code, and not a line of a quotation."""
    return not line.startswith(("    ", "\t")) and not line.lstrip().startswith(">")


def _cells(line: str) -> list[str] | None:
    """The cells of the line, or ``None`` if it has no pipe that separates cells."""
    parts = _UNESCAPED_PIPE.split(line.strip())
    if len(parts) == 1:
        return None
    if parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return [part.strip().replace("\\|", "|") for part in parts]


def _is_delimiter_row(line: str, width: int) -> bool:
    cells = _cells(line)
    return (
        cells is not None
        and len(cells) == width
        and all(_DELIMITER_CELL.fullmatch(cell) for cell in cells)
    )


def _fitted(cells: list[str], width: int) -> tuple[str, ...]:
    return tuple((cells + [""] * width)[:width])


__all__ = ["PipeTable", "read_pipe_tables"]
