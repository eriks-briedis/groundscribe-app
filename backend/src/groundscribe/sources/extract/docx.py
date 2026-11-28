"""Word files: headings, list items, paragraphs and table rows, in order."""

from __future__ import annotations

import io
import re
import zipfile

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.result import ExtractedSegment, Extraction, Locator
from groundscribe.sources.limits import MAX_DOCX_COMPRESSION_RATIO, MAX_DOCX_UNPACKED_BYTES

NOT_A_DOCX = "This file is named like a Word document but is not one."
TOO_LARGE_UNPACKED = "This file is too large when unpacked."

_HEADING = re.compile(r"Heading (\d+)")
_SEPARATOR = "\n\n"


def extract_docx(data: bytes) -> Extraction:
    """Each block of the document, joined by a blank line and numbered from 1."""
    _check_package(data)
    document = Document(io.BytesIO(data))
    pieces: list[tuple[SegmentKind, str]] = []
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            pieces.extend(_paragraph(item))
        elif isinstance(item, Table):
            pieces.extend(_table_rows(item))

    text = ""
    segments: list[ExtractedSegment] = []
    for number, (kind, piece) in enumerate(pieces, start=1):
        start = len(text) + (len(_SEPARATOR) if text else 0)
        text += (_SEPARATOR if text else "") + piece
        locator: Locator = {"paragraph": number}
        segments.append(ExtractedSegment(kind, piece, start, start + len(piece), locator))
    return Extraction(text=text, segments=segments, locator_kind=LocatorKind.PARAGRAPH)


def _check_package(data: bytes) -> None:
    """Refuse what is not a Word package, and what would unpack to too much."""
    try:
        package = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise Unreadable(NOT_A_DOCX) from None
    with package:
        members = package.infolist()
        if "word/document.xml" not in {member.filename for member in members}:
            raise Unreadable(NOT_A_DOCX)
        if sum(member.file_size for member in members) > MAX_DOCX_UNPACKED_BYTES or any(
            member.file_size > MAX_DOCX_COMPRESSION_RATIO * max(member.compress_size, 1)
            for member in members
        ):
            raise Unreadable(TOO_LARGE_UNPACKED)


def _paragraph(paragraph: Paragraph) -> list[tuple[SegmentKind, str]]:
    text = paragraph.text.strip()
    if not text:
        return []
    style = paragraph.style.name if paragraph.style is not None else ""
    heading = _HEADING.fullmatch(style or "")
    if heading:
        return [(SegmentKind.HEADING, f"{'#' * int(heading.group(1))} {text}")]
    if (style or "").startswith("List"):
        return [(SegmentKind.LIST, f"- {text}")]
    return [(SegmentKind.PARAGRAPH, text)]


def _table_rows(table: Table) -> list[tuple[SegmentKind, str]]:
    rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
    return [(SegmentKind.PARAGRAPH, row) for row in rows if row.replace("|", "").strip()]


__all__ = ["NOT_A_DOCX", "TOO_LARGE_UNPACKED", "extract_docx"]
