"""The tables of a source: what a writer can choose rows and columns from. No model is asked.

A table is a CSV or TSV file (one table, the file), or a pipe table in a Markdown source
(each one, in the order they stand). It is read from the extracted text of a revision, so
the table of an earlier revision is as readable as the newest one's.

Rows are numbered as a CSV's are: the header is row 0 and the first data row is row 1. A
pipe table's rows are numbered the same way from its own header. A value is the text of its
cell with each line break read as a space and the spaces at either end taken off; a row
shorter than the header is filled up with empty values, and cells beyond the header are not
part of the table.

Columns are addressed by name, so each name must be one: an empty name is ``Column N``, N
being its place counted from 1, and a name that an earlier column already has gets `` (2)``,
`` (3)`` and so on after it, the first free number. The labels of the tables of one source
are told apart the same way: two tables under one heading are ``Results`` and ``Results (2)``.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.sources.enums import RevisionStatus
from groundscribe.sources.extract.csv import table_rows
from groundscribe.sources.formats import Format, kind_of
from groundscribe.sources.models import Source, SourceRevision
from groundscribe.sources.pipe_tables import read_pipe_tables
from groundscribe.sources.reading import SourceReader
from groundscribe.storage.blob_store import BlobStorage


@dataclass(frozen=True)
class SourceTable:
    """One table of a revision."""

    #: Its place among the tables of the revision, counted from 0.
    index: int
    #: What it is called: a CSV's is its source's name, a pipe table's the heading above it
    #: or ``Table N``.
    label: str
    columns: tuple[str, ...]
    #: The data rows: row number ``n`` is ``rows[n - 1]``.
    rows: tuple[tuple[str, ...], ...]

    def value(self, row: int, column: str) -> str | None:
        """The value at a row number and a column name, or ``None`` if the table has no such
        row or no such column."""
        if column not in self.columns or not 1 <= row <= len(self.rows):
            return None
        return self.rows[row - 1][self.columns.index(column)]


def read_tables(name: str, file_name: str, text: str) -> list[SourceTable]:
    """The tables in the extracted ``text`` of a file called ``file_name``, of the source
    called ``name``. A file of a kind that has none gives an empty list."""
    match kind_of(file_name).format:
        case Format.CSV:
            return _delimited(name, text, ",")
        case Format.TSV:
            return _delimited(name, text, "\t")
        case Format.MARKDOWN:
            found = read_pipe_tables(text)
            labels = addressable(
                [each.heading or f"Table {place}" for place, each in enumerate(found, 1)]
            )
            return [
                _table(index, label, list(each.header), [list(row) for row in each.rows])
                for index, (label, each) in enumerate(zip(labels, found, strict=True))
            ]
    return []


def addressable(names: list[str]) -> list[str]:
    """The names as columns (or labels) are told apart: none empty, none the same as an
    earlier one."""
    taken: set[str] = set()
    result: list[str] = []
    for place, name in enumerate(names, start=1):
        base = name or f"Column {place}"
        candidate, number = base, 1
        while candidate in taken:
            number += 1
            candidate = f"{base} ({number})"
        taken.add(candidate)
        result.append(candidate)
    return result


def value_of(cell: str) -> str:
    """What a cell of a source is as a value."""
    return cell.replace("\n", " ").strip()


def _delimited(name: str, text: str, delimiter: str) -> list[SourceTable]:
    rows = table_rows(text, delimiter)
    return [_table(0, name, rows[0], rows[1:])] if rows else []


def _table(index: int, label: str, header: list[str], rows: list[list[str]]) -> SourceTable:
    width = len(header)
    return SourceTable(
        index=index,
        label=label,
        columns=tuple(addressable([value_of(cell) for cell in header])),
        rows=tuple(tuple(value_of(cell) for cell in (row + [""] * width)[:width]) for row in rows),
    )


class SourceTables:
    """Reads the tables of sources. Bound to a session; reads only."""

    def __init__(self, session: Session, blobs: BlobStorage) -> None:
        self._session = session
        self._reader = SourceReader(session, blobs)

    def newest_read(self, source: Source) -> SourceRevision | None:
        """The source's newest revision whose text was read, if any was."""
        return self._session.scalars(
            select(SourceRevision)
            .where(
                SourceRevision.source_id == source.id, SourceRevision.status == RevisionStatus.READY
            )
            .order_by(SourceRevision.ordinal.desc())
            .limit(1)
        ).one_or_none()

    def revision(self, source: Source, ordinal: int) -> SourceRevision | None:
        """The source's revision ``ordinal`` if it exists and was read."""
        return self._session.scalars(
            select(SourceRevision).where(
                SourceRevision.source_id == source.id,
                SourceRevision.ordinal == ordinal,
                SourceRevision.status == RevisionStatus.READY,
            )
        ).one_or_none()

    def of(self, source: Source, revision: SourceRevision) -> list[SourceTable]:
        """The tables of a revision that was read."""
        return read_tables(source.name, revision.file_name, self._reader.text(revision))


__all__ = [
    "SourceTable",
    "SourceTables",
    "addressable",
    "read_tables",
    "value_of",
]
