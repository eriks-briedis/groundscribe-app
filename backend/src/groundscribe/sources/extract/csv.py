"""Delimited tables: ``.csv`` and ``.tsv``.

The text is the file's own, and each data row is the lines it came from, so a
row that holds quoted line breaks spans several lines of text.
"""

from __future__ import annotations

import csv
from itertools import accumulate

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.extract.result import ExtractedSegment, Extraction
from groundscribe.sources.extract.text import read_text
from groundscribe.sources.limits import MAX_CSV_ROWS

_DELIMITERS = (",", "\t", ";")


def extract_csv(data: bytes, *, default_delimiter: str, max_rows: int = MAX_CSV_ROWS) -> Extraction:
    """A table: the header is row 0, and each data row after it is a segment."""
    text = read_text(data)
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


def _delimiter(lines: list[str], default: str) -> str:
    """The delimiter that splits the first non-blank line into the most columns."""
    header = next((line for line in lines if line.strip()), "")
    candidates = (default, *(d for d in _DELIMITERS if d != default))
    return max(candidates, key=lambda d: len(next(csv.reader([header], delimiter=d), [])))


__all__ = ["extract_csv"]
