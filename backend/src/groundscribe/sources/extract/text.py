"""Text and Markdown files, and pasted text."""

from __future__ import annotations

import contextlib

from groundscribe.sources.enums import LocatorKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import Deadline
from groundscribe.sources.extract.result import ExtractedSegment, Extraction
from groundscribe.sources.segmenting import split_blocks

NOT_TEXT = "This file is not text that could be read."

_UTF8_BOM = b"\xef\xbb\xbf"
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


def read_text(data: bytes) -> str:
    """``data`` as text with ``\\n`` line endings.

    A NUL is never text, and neither database stores one.
    """
    text = _decode(data)
    if "\x00" in text:
        raise Unreadable(NOT_TEXT)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _decode(data: bytes) -> str:
    """UTF-8, with or without a byte order mark, or UTF-16 when a mark says so."""
    try:
        return data.removeprefix(_UTF8_BOM).decode("utf-8")
    except UnicodeDecodeError:
        pass
    if data.startswith(_UTF16_BOMS):
        with contextlib.suppress(UnicodeDecodeError):
            return data.decode("utf-16")
    raise Unreadable(NOT_TEXT)


def extract_text(data: bytes, *, markdown: bool, deadline: Deadline | None = None) -> Extraction:
    """Blocks of lines, each addressed by its first and last line."""
    text = read_text(data)
    segments = [
        ExtractedSegment(
            kind=block.kind,
            text=text[block.start : block.end],
            char_start=block.start,
            char_end=block.end,
            locator={"line_start": block.line_start, "line_end": block.line_end},
        )
        for block in split_blocks(text, markdown=markdown, deadline=deadline)
    ]
    return Extraction(text=text, segments=segments, locator_kind=LocatorKind.LINE)


__all__ = ["NOT_TEXT", "extract_text", "read_text"]
