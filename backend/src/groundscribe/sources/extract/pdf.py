"""PDF files: text page by page, then paragraph by paragraph."""

from __future__ import annotations

import io

from pypdf import PasswordType, PdfReader

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import Deadline
from groundscribe.sources.extract.result import ExtractedSegment, Extraction
from groundscribe.sources.limits import MAX_PDF_PAGES
from groundscribe.sources.segmenting import paragraph_spans

PASSWORD_PROTECTED = "This PDF is password-protected."
NO_TEXT = "No text was found in this PDF. It may be a scan."
NOT_A_PDF = "This file is named like a PDF but is not one."

_SIGNATURE = b"%PDF-"
_PAGE_SEPARATOR = "\n\n"


def extract_pdf(
    data: bytes, *, max_pages: int = MAX_PDF_PAGES, deadline: Deadline | None = None
) -> Extraction:
    """Pages joined by a blank line; a passage is a page and a paragraph on it.

    Asks ``deadline``, if there is one, before each page.
    """
    if not data.startswith(_SIGNATURE):
        raise Unreadable(NOT_A_PDF)
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and reader.decrypt("") is PasswordType.NOT_DECRYPTED:
        raise Unreadable(PASSWORD_PROTECTED)

    text = ""
    segments: list[ExtractedSegment] = []
    for number, page in enumerate(reader.pages[:max_pages], start=1):
        if deadline is not None:
            deadline.check()
        page_text = _clean(page.extract_text()).strip()
        if not page_text:
            continue
        offset = len(text) + (len(_PAGE_SEPARATOR) if text else 0)
        text += (_PAGE_SEPARATOR if text else "") + page_text
        for paragraph, (start, end) in enumerate(paragraph_spans(page_text), start=1):
            segments.append(
                ExtractedSegment(
                    kind=SegmentKind.PARAGRAPH,
                    text=page_text[start:end],
                    char_start=offset + start,
                    char_end=offset + end,
                    locator={"page": number, "paragraph": paragraph},
                )
            )
    if not segments:
        raise Unreadable(NO_TEXT)
    note = (
        f"Only the first {max_pages:,} pages were read." if len(reader.pages) > max_pages else None
    )
    return Extraction(text=text, segments=segments, locator_kind=LocatorKind.PAGE, note=note)


def _clean(text: str) -> str:
    """``text`` with line endings as ``\\n``, and without what a database cannot store.

    A PDF's text is whatever its fonts decode to: it can hold a NUL, or half of
    a surrogate pair that no encoding can write.
    """
    return (
        text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\x00", "")
        .encode("utf-8", errors="replace")
        .decode("utf-8")
    )


__all__ = ["NOT_A_PDF", "NO_TEXT", "PASSWORD_PROTECTED", "extract_pdf"]
