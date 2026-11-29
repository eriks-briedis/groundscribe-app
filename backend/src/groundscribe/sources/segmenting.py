"""Cutting plain text into blocks: where a passage starts and ends, and which lines it is.

Blocks are separated by blank lines. A fenced code block (a line of three or
more backticks or tildes, up to a line of at least as many of the same) is one
block however many blank lines it holds. In Markdown a heading line is a block
of its own, and the other blocks are told apart by how their lines begin.

Every fence is paired with its closing line in one pass over the lines, so the
cost grows with the length of the text however many lines open a fence that is
never closed.
"""

from __future__ import annotations

import heapq
import re
from dataclasses import dataclass

from groundscribe.sources.enums import SegmentKind
from groundscribe.sources.extract.deadline import Deadline

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FENCE_CLOSING = re.compile(r" {0,3}(`+|~+)\s*")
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


def split_blocks(text: str, *, markdown: bool, deadline: Deadline | None = None) -> list[Block]:
    """The blocks of ``text``, whose line endings are already ``\\n``.

    Asks ``deadline``, if there is one, before each block.
    """
    lines = _lines(text)
    fences = _fence_ends(lines)
    blocks: list[Block] = []
    index = 0
    while index < len(lines):
        if deadline is not None:
            deadline.check()
        if lines[index].blank:
            index += 1
            continue
        last = fences.get(index)
        if last is not None:
            kind = SegmentKind.CODE
        elif markdown and _HEADING.match(lines[index].text):
            last, kind = index, SegmentKind.HEADING
        else:
            last = _paragraph_end(lines, index, fences, markdown=markdown)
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


def _fence_ends(lines: list[_Line]) -> dict[int, int]:
    """For each line that opens a fence, the line that closes it.

    A line opens a fence when it starts with three or more backticks or
    tildes, and the fence ends at the first later line holding only at least as
    many of the same character. A line that opens a fence nothing closes is not
    in the result: it is text like any other.

    One pass, with the openers still waiting for a close kept by marker
    character, shortest marker first: a closing line settles every waiting
    opener whose marker is no longer than it, and each opener is settled once.
    """
    ends: dict[int, int] = {}
    waiting: dict[str, list[tuple[int, int]]] = {"`": [], "~": []}
    for number, line in enumerate(lines):
        closing = _FENCE_CLOSING.fullmatch(line.text)
        if closing is not None:
            run = closing.group(1)
            openers = waiting[run[0]]
            while openers and openers[0][0] <= len(run):
                ends[heapq.heappop(openers)[1]] = number
        opening = _FENCE.match(line.text)
        if opening is not None:
            marker = opening.group(1)
            heapq.heappush(waiting[marker[0]], (len(marker), number))
    return ends


def _paragraph_end(
    lines: list[_Line], first: int, fences: dict[int, int], *, markdown: bool
) -> int:
    """The last line of the paragraph that starts at ``first``."""
    last = first
    while last + 1 < len(lines) and _continues(
        lines[last + 1], last + 1, fences, markdown=markdown
    ):
        last += 1
    return last


def _continues(line: _Line, index: int, fences: dict[int, int], *, markdown: bool) -> bool:
    """Whether the line at ``index`` belongs to the paragraph above it."""
    return not line.blank and index not in fences and not (markdown and _HEADING.match(line.text))


def _kind_of(lines: list[_Line]) -> SegmentKind:
    if all(_LIST_ITEM.match(line.text) for line in lines):
        return SegmentKind.LIST
    if all(_QUOTE.match(line.text) for line in lines):
        return SegmentKind.QUOTE
    return SegmentKind.PARAGRAPH


__all__ = ["Block", "paragraph_spans", "split_blocks"]
