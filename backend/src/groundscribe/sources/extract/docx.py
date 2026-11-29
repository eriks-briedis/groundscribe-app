"""Word files: headings, list items, paragraphs and table rows, in order."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator

from docx import Document
from docx.document import Document as WordDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import Deadline
from groundscribe.sources.extract.result import ExtractedSegment, Extraction, Locator
from groundscribe.sources.limits import MAX_DOCX_COMPRESSION_RATIO, MAX_DOCX_UNPACKED_BYTES

NOT_A_DOCX = "This file is named like a Word document but is not one."
DAMAGED_DOCX = "This Word document is damaged or incomplete, so it could not be read."
TOO_LARGE_UNPACKED = "This file is too large when unpacked."

_HEADING = re.compile(r"Heading (\d+)")
_SEPARATOR = "\n\n"

#: A run that is part of the text: not tracked as deleted or moved away, and not
#: in a text box, whose paragraphs are not part of the flow of the document.
_LIVE_RUNS = (
    "./descendant::w:r[not(ancestor::w:del) and not(ancestor::w:moveFrom) "
    "and not(ancestor::w:txbxContent)]"
)


def extract_docx(data: bytes, *, deadline: Deadline | None = None) -> Extraction:
    """Each block of the document, joined by a blank line and numbered from 1.

    Asks ``deadline``, if there is one, before each paragraph and table row.
    """
    _check_package(data)
    document = _open(data)
    pieces: list[tuple[SegmentKind, str]] = []
    for item in _blocks(document.element.body, document):
        if deadline is not None:
            deadline.check()
        if isinstance(item, Paragraph):
            pieces.extend(_paragraph(item))
        else:
            pieces.extend(_table_rows(item, deadline))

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


def _open(data: bytes) -> WordDocument:
    """The package as a document, or the refusal for one that is not a whole Word file.

    A package missing the parts that say where its main document is, or holding
    XML that does not parse, is a damaged file and not a fault in reading it.
    """
    try:
        return Document(io.BytesIO(data))
    # XML that does not parse raises lxml's ``XMLSyntaxError``, a ``SyntaxError``.
    except (KeyError, PackageNotFoundError, SyntaxError, zipfile.BadZipFile):
        raise Unreadable(DAMAGED_DOCX) from None


def _blocks(element: BaseOxmlElement, parent: object) -> Iterator[Paragraph | Table]:
    """The paragraphs and tables directly in ``element``, in order.

    A content control (a table of contents, a cover page, a form field) wraps
    its blocks in an element of its own, and they are read as if it were not there.
    """
    for child in element.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)  # type: ignore[arg-type]
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)  # type: ignore[arg-type]
        elif child.tag == qn("w:sdt"):
            for content in child.iterchildren(qn("w:sdtContent")):
                yield from _blocks(content, parent)


def _text(paragraph: Paragraph) -> str:
    """The words of the paragraph, tracked insertions, links, fields and controls included."""
    runs = paragraph._p.xpath(_LIVE_RUNS)
    return "".join(Run(run, paragraph).text for run in runs)


def _paragraph(paragraph: Paragraph) -> list[tuple[SegmentKind, str]]:
    text = _text(paragraph).strip()
    if not text:
        return []
    style = paragraph.style.name if paragraph.style is not None else ""
    heading = _HEADING.fullmatch(style or "")
    if heading:
        return [(SegmentKind.HEADING, f"{'#' * int(heading.group(1))} {text}")]
    if (style or "").startswith("List"):
        return [(SegmentKind.LIST, f"- {text}")]
    return [(SegmentKind.PARAGRAPH, text)]


def _table_rows(table: Table, deadline: Deadline | None) -> list[tuple[SegmentKind, str]]:
    rows = []
    for row in table.rows:
        if deadline is not None:
            deadline.check()
        # The cells that are there, not one per grid column: a merged cell is read once.
        cells = (_Cell(cell, table) for cell in row._tr.tc_lst)
        rows.append(" | ".join(_cell_text(cell, deadline) for cell in cells))
    return [(SegmentKind.PARAGRAPH, row) for row in rows if row.replace("|", "").strip()]


def _cell_text(cell: _Cell, deadline: Deadline | None) -> str:
    """What a cell holds: its paragraphs, and the rows of a table inside it."""
    words = []
    for item in _blocks(cell._tc, cell):
        if isinstance(item, Paragraph):
            words.append(_text(item).strip())
        else:
            words.extend(row for _, row in _table_rows(item, deadline))
    return " ".join(word for word in words if word)


__all__ = ["DAMAGED_DOCX", "NOT_A_DOCX", "TOO_LARGE_UNPACKED", "extract_docx"]
