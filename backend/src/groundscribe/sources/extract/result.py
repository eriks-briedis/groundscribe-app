"""What every extractor returns, and the limit they all share.

The rule each extractor keeps: for every segment,
``text[segment.char_start:segment.char_end] == segment.text``. Offsets are
Python string indexes, so a passage can be cut out of the text and shown.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable

TOO_LONG = "This file is too long to be read as text."
NOT_ALL_READ = "The rest of the text was not read because it is too long."

#: Where a segment is, in the form its extractor's locator kind describes.
Locator = dict[str, Any]


@dataclass(frozen=True)
class ExtractedSegment:
    kind: SegmentKind
    text: str
    char_start: int
    char_end: int
    locator: Locator


@dataclass(frozen=True)
class Extraction:
    """A file's text, cut into located segments.

    ``note`` says what was left unread when the file was read only in part.
    """

    text: str
    segments: list[ExtractedSegment]
    locator_kind: LocatorKind
    note: str | None = None


def within(extraction: Extraction, max_chars: int) -> Extraction:
    """``extraction`` cut after its last segment that ends within ``max_chars``."""
    if len(extraction.text) <= max_chars:
        return extraction
    kept = [segment for segment in extraction.segments if segment.char_end <= max_chars]
    if not kept:
        raise Unreadable(TOO_LONG)
    return replace(
        extraction,
        text=extraction.text[: kept[-1].char_end],
        segments=kept,
        note=" ".join(filter(None, (extraction.note, NOT_ALL_READ))),
    )


__all__ = ["NOT_ALL_READ", "TOO_LONG", "ExtractedSegment", "Extraction", "Locator", "within"]
