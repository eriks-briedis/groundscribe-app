"""Delimited tables: ``.csv`` and ``.tsv``.

The text is the file's own, and each data row is the lines it came from, so a
row that holds quoted line breaks spans several lines of text.
"""

from __future__ import annotations

import csv
from itertools import accumulate

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import Deadline
from groundscribe.sources.extract.result import ExtractedSegment, Extraction
from groundscribe.sources.extract.text import read_text
from groundscribe.sources.limits import MAX_CSV_ROWS

NOT_VALID_CSV = "The file is not valid CSV: a quoted field is never closed or is too long."

_DELIMITERS = (",", "\t", ";")


def extract_csv(
    data: bytes,
    *,
    default_delimiter: str,
    max_rows: int = MAX_CSV_ROWS,
    deadline: Deadline | None = None,
) -> Extraction:
    """A table: the header is row 0, and each data row after it is a segment.

    Asks ``deadline``, if there is one, before each row.
    """
    text = read_text(data)
    try:
        return _read_rows(text, default_delimiter, max_rows, deadline)
    except csv.Error:
        # A quote that is never closed swallows the rest of the file into one
        # field, which the csv module refuses past its field size limit.
        raise Unreadable(NOT_VALID_CSV) from None


def _read_rows(
    text: str, default_delimiter: str, max_rows: int, deadline: Deadline | None
) -> Extraction:
    lines = text.split("\n")
    # Where each line starts, and one more entry for where the text would go on.
    starts = [0, *accumulate(len(line) + 1 for line in lines)]
    reader = csv.reader(
        (f"{line}\n" for line in lines), delimiter=_delimiter(lines, default_delimiter)
    )

    segments: list[ExtractedSegment] = []
    columns: list[str] = []
    first_line = 0
    capped = False
    for row in reader:
        if deadline is not None:
            deadline.check()
        last_line = reader.line_num
        if row:
            if len(segments) > max_rows:
                capped = True
                break
            if not segments:
                columns = row
            start, end = starts[first_line], starts[last_line] - 1
            segments.append(
                ExtractedSegment(
                    kind=SegmentKind.ROW,
                    text=text[start:end],
                    char_start=start,
                    char_end=end,
                    locator={"row": len(segments), "columns": columns},
                )
            )
        first_line = last_line
    if not capped:
        return Extraction(text=text, segments=segments, locator_kind=LocatorKind.ROW)
    return Extraction(
        text=text[: segments[-1].char_end],
        segments=segments,
        locator_kind=LocatorKind.ROW,
        note=f"Only the first {max_rows:,} rows were read.",
    )


def table_rows(text: str, default_delimiter: str) -> list[list[str]]:
    """The cells of each row of the text of a table the way :func:`extract_csv` read it.

    A blank line is not a row, so the position of a row in the list is its row number: the
    header is row 0. ``text`` is the extracted text, which has been read once without error.
    """
    lines = text.split("\n")
    reader = csv.reader(
        (f"{line}\n" for line in lines), delimiter=_delimiter(lines, default_delimiter)
    )
    return [row for row in reader if row]


def _delimiter(lines: list[str], default: str) -> str:
    """The delimiter that splits the first non-blank line into the most columns."""
    header = next((line for line in lines if line.strip()), "")
    candidates = (default, *(d for d in _DELIMITERS if d != default))
    return max(candidates, key=lambda d: len(next(csv.reader([header], delimiter=d), [])))


__all__ = ["NOT_VALID_CSV", "extract_csv", "table_rows"]
