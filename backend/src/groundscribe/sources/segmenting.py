"""Cutting plain text into blocks: where a passage starts and ends, and which lines it is.

Blocks are separated by blank lines. A fenced code block (a line of three or
more backticks or tildes, up to a line of at least as many of the same) is one
block however many blank lines it holds. In Markdown a heading line is a block
of its own, and the other blocks are told apart by how their lines begin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from groundscribe.sources.enums import SegmentKind

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)\s")
_QUOTE = re.compile(r"^\s*>")


@dataclass(frozen=True)
class Block:
    """A run of lines: ``text[start:end]``, lines ``line_start`` to ``line_end``, 1-based."""

    kind: SegmentKind
    start: int
    end: int
    line_start: int
    line_end: int


@dataclass(frozen=True)
class _Line:
    start: int
    text: str

    @property
    def end(self) -> int:
        return self.start + len(self.text)

    @property
    def blank(self) -> bool:
        return not self.text.strip()


def split_blocks(text: str, *, markdown: bool) -> list[Block]:
    """The blocks of ``text``, whose line endings are already ``\\n``."""
    lines = _lines(text)
    blocks: list[Block] = []
    index = 0
    while index < len(lines):
        if lines[index].blank:
            index += 1
            continue
        last = _fence_end(lines, index)
        if last is not None:
            kind = SegmentKind.CODE
        elif markdown and _HEADING.match(lines[index].text):
            last, kind = index, SegmentKind.HEADING
        else:
            last = _paragraph_end(lines, index, markdown=markdown)
            kind = _kind_of(lines[index : last + 1]) if markdown else SegmentKind.PARAGRAPH
        blocks.append(Block(kind, lines[index].start, lines[last].end, index + 1, last + 1))
        index = last + 1
    return blocks


def paragraph_spans(text: str) -> list[tuple[int, int]]:
    """Where each run of non-blank lines starts and ends in ``text``."""
    spans: list[tuple[int, int]] = []
    first: _Line | None = None
    last: _Line | None = None
    for line in _lines(text):
        if not line.blank:
            first = first or line
            last = line
        elif first is not None and last is not None:
            spans.append((first.start, last.end))
            first = None
    if first is not None and last is not None:
        spans.append((first.start, last.end))
    return spans


def _lines(text: str) -> list[_Line]:
    lines: list[_Line] = []
    start = 0
    for part in text.split("\n"):
        lines.append(_Line(start, part))
        start += len(part) + 1
    return lines


def _fence_end(lines: list[_Line], index: int) -> int | None:
    """The line closing the fence that line ``index`` opens; ``None`` if it opens none."""
    opening = _FENCE.match(lines[index].text)
    if opening is None:
        return None
    marker = opening.group(1)
    closing = re.compile(rf" {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*")
    for later in range(index + 1, len(lines)):
        if closing.fullmatch(lines[later].text):
            return later
    return None


def _paragraph_end(lines: list[_Line], first: int, *, markdown: bool) -> int:
    """The last line of the paragraph that starts at ``first``."""
    last = first
    while last + 1 < len(lines) and _continues(lines, last + 1, markdown=markdown):
        last += 1
    return last


def _continues(lines: list[_Line], index: int, *, markdown: bool) -> bool:
    """Whether line ``index`` belongs to the paragraph above it."""
    line = lines[index]
    return (
        not line.blank
        and _fence_end(lines, index) is None
        and not (markdown and _HEADING.match(line.text))
    )


def _kind_of(lines: list[_Line]) -> SegmentKind:
    if all(_LIST_ITEM.match(line.text) for line in lines):
        return SegmentKind.LIST
    if all(_QUOTE.match(line.text) for line in lines):
        return SegmentKind.QUOTE
    return SegmentKind.PARAGRAPH


__all__ = ["Block", "paragraph_spans", "split_blocks"]
