"""Which file is read how: the extension chooses the reader, the bytes confirm it.

Each reader checks that the bytes are what the name claims (a PDF starts with
``%PDF-``, a Word file is a zip holding ``word/document.xml``, text decodes)
and refuses with a sentence if they are not.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath

from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.csv import extract_csv
from groundscribe.sources.extract.deadline import Deadline
from groundscribe.sources.extract.docx import extract_docx
from groundscribe.sources.extract.pdf import extract_pdf
from groundscribe.sources.extract.result import Extraction, within
from groundscribe.sources.extract.text import extract_text
from groundscribe.sources.limits import MAX_EXTRACTED_CHARS, MAX_SEGMENTS

EMPTY = "This file is empty."
UNSUPPORTED = (
    "This kind of file cannot be read as text. The original is kept and can be cited by hand."
)
TOO_MANY_SEGMENTS = (
    f"The file has too many rows or paragraphs to be used as a source (more than {MAX_SEGMENTS:,})."
)

OCTET_STREAM = "application/octet-stream"
MARKDOWN_MEDIA_TYPE = "text/markdown"


class Format(StrEnum):
    MARKDOWN = "markdown"
    PLAIN = "plain"
    CSV = "csv"
    TSV = "tsv"
    PDF = "pdf"
    DOCX = "docx"
    OTHER = "other"


@dataclass(frozen=True)
class FileKind:
    format: Format
    media_type: str


_TEXT_TYPES = {
    ".txt": "text/plain",
    ".text": "text/plain",
    ".log": "text/plain",
    ".rst": "text/x-rst",
    ".json": "application/json",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".toml": "application/toml",
    ".py": "text/x-python",
    ".js": "text/javascript",
    ".ts": "text/typescript",
    ".sql": "application/sql",
    ".sh": "application/x-sh",
}

_KINDS: dict[str, FileKind] = {
    ".md": FileKind(Format.MARKDOWN, MARKDOWN_MEDIA_TYPE),
    ".markdown": FileKind(Format.MARKDOWN, MARKDOWN_MEDIA_TYPE),
    ".csv": FileKind(Format.CSV, "text/csv"),
    ".tsv": FileKind(Format.TSV, "text/tab-separated-values"),
    ".pdf": FileKind(Format.PDF, "application/pdf"),
    ".docx": FileKind(
        Format.DOCX, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ),
    **{extension: FileKind(Format.PLAIN, media) for extension, media in _TEXT_TYPES.items()},
}

_READERS: dict[Format, Callable[[bytes, Deadline], Extraction]] = {
    Format.MARKDOWN: lambda data, deadline: extract_text(data, markdown=True, deadline=deadline),
    Format.PLAIN: lambda data, deadline: extract_text(data, markdown=False, deadline=deadline),
    Format.CSV: lambda data, deadline: extract_csv(data, default_delimiter=",", deadline=deadline),
    Format.TSV: lambda data, deadline: extract_csv(data, default_delimiter="\t", deadline=deadline),
    Format.PDF: lambda data, deadline: extract_pdf(data, deadline=deadline),
    Format.DOCX: lambda data, deadline: extract_docx(data, deadline=deadline),
}


#: The extensions of the files that have a reader, in a stable order.
READABLE_EXTENSIONS: tuple[str, ...] = tuple(
    sorted(extension for extension, kind in _KINDS.items() if kind.format in _READERS)
)

#: The formats whose bytes are text, which is what can be given as text and not as a file.
TEXT_FORMATS = frozenset({Format.MARKDOWN, Format.PLAIN, Format.CSV, Format.TSV})

#: Their extensions, in a stable order.
TEXT_EXTENSIONS: tuple[str, ...] = tuple(
    sorted(extension for extension, kind in _KINDS.items() if kind.format in TEXT_FORMATS)
)


def kind_of(file_name: str) -> FileKind:
    """What the name's extension says the file is."""
    return _KINDS.get(PurePath(file_name).suffix.lower(), FileKind(Format.OTHER, OCTET_STREAM))


def extract(file_name: str, data: bytes, *, deadline: Deadline | None = None) -> Extraction:
    """The text of ``data`` and where each passage of it is.

    Reading stops, as unreadable, when ``deadline`` passes: a new one of
    :data:`~groundscribe.sources.limits.READ_TIME_LIMIT_SECONDS` unless given.

    Raises :class:`~groundscribe.sources.errors.Unreadable` with the sentence
    that says why not. Any other exception is a fault in reading this file.
    """
    if not data:
        raise Unreadable(EMPTY)
    reader = _READERS.get(kind_of(file_name).format)
    if reader is None:
        raise Unreadable(UNSUPPORTED)
    extraction = within(reader(data, deadline or Deadline()), MAX_EXTRACTED_CHARS)
    if not extraction.text.strip():
        raise Unreadable(EMPTY)
    if len(extraction.segments) > MAX_SEGMENTS:
        raise Unreadable(TOO_MANY_SEGMENTS)
    return extraction


__all__ = [
    "EMPTY",
    "MARKDOWN_MEDIA_TYPE",
    "READABLE_EXTENSIONS",
    "TEXT_EXTENSIONS",
    "TEXT_FORMATS",
    "TOO_MANY_SEGMENTS",
    "UNSUPPORTED",
    "FileKind",
    "Format",
    "extract",
    "kind_of",
]
