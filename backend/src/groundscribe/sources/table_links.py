"""Whether the tables of an article still say what their sources say. No model is asked.

A table made from a source remembers where its values came from: the source, the revision,
the table in it, and the column names and row numbers it took (``origin`` in
``docs/document-format.md``). Nothing about its state is stored. It is worked out when asked,
from the saved article and from the text of the revisions, which are all kept.

- **Out of date.** A chosen cell has another value in the source's newest revision that was
  read than it had in the revision it was copied from. A row or column that is gone from
  the newest revision has no value there, so a cell it held is out of date until the table
  is updated; one that was gone already from the revision the table was copied from is not.
  A source with no such revision, or one whose table is gone, has lost every chosen cell.
- **Gone.** A chosen row or column the newest revision does not have, whenever it went. This
  is information: it does not make a table out of date, since there is nothing to update
  it with.
- **Changed by hand.** The text of a cell is not the value it was copied as. A header is
  the writer's to rename and is never compared.
- **Source removed.** The source is not one of the project's any longer.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.accounts.errors import NotFound
from groundscribe.document import table_nodes, table_texts
from groundscribe.projects.models import Article
from groundscribe.projects.revisions import RevisionLog
from groundscribe.sources.errors import NotReady
from groundscribe.sources.models import Source, SourceRevision
from groundscribe.sources.tables import SourceTable, SourceTables
from groundscribe.storage.blob_store import BlobStorage


class LinkState(StrEnum):
    CURRENT = "current"
    OUT_OF_DATE = "out_of_date"
    SOURCE_REMOVED = "source_removed"


@dataclass(frozen=True)
class CellPlace:
    """A cell of the table: its data row and its column, counted from 0."""

    row_index: int
    column_index: int


@dataclass(frozen=True)
class StaleCell(CellPlace):
    """A chosen cell whose value in the source is not the one it was copied as; ``now`` is
    the value in the source today, or ``None`` if the row or the column is gone."""

    now: str | None


@dataclass(frozen=True)
class TableLink:
    """A table with an origin, and how it stands against its source.

    ``rows`` and ``columns`` are the origin's: the source's row numbers and column names
    that the table's rows and columns were copied from, in the table's order.
    """

    table_id: str
    source_id: str
    #: ``None`` once the source is removed.
    source_title: str | None
    state: LinkState
    rows: tuple[int, ...]
    columns: tuple[str, ...]
    changed_by_hand: tuple[CellPlace, ...]
    stale: tuple[StaleCell, ...]
    missing_rows: tuple[int, ...]
    missing_columns: tuple[str, ...]


@dataclass(frozen=True)
class FreshRow:
    """The values of one chosen row of the source, one for each chosen column; ``None`` where
    the row or the column is gone."""

    row: int
    cells: tuple[str | None, ...]


@dataclass(frozen=True)
class FreshTable:
    """The chosen cells of a table as the source's newest revision that was read has them."""

    table_id: str
    source_id: str
    #: The ordinal of that revision, which the table's origin takes as its own on an update.
    revision: int
    columns: tuple[str, ...]
    rows: tuple[FreshRow, ...]


class TableLinks:
    """The links of an article's tables. Bound to a session; reads only."""

    def __init__(self, session: Session, blobs: BlobStorage) -> None:
        self._session = session
        self._log = RevisionLog(session, blobs)
        self._tables = SourceTables(session, blobs)
        self._read: dict[tuple[str, int], list[SourceTable]] = {}

    def of_article(self, article: Article) -> list[TableLink]:
        """The state of each table with an origin in the saved article, in article order."""
        return [self._link(article, table) for table in self._linked(article)]

    def fresh(self, article: Article, table_id: str) -> FreshTable:
        """The values of the table's chosen cells in the newest revision of its source that was
        read.

        Raises :class:`~groundscribe.accounts.errors.NotFound` if the saved article has no
        such table with an origin, or its source is gone, and
        :class:`~groundscribe.sources.errors.NotReady` if no revision of the source was read.
        """
        table = next((t for t in self._linked(article) if t["attrs"]["id"] == table_id), None)
        if table is None:
            raise NotFound("No such table.")
        origin = table["attrs"]["origin"]
        source = self._source(article, origin["sourceId"])
        if source is None:
            raise NotFound("The source of this table has been removed.")
        newest = self._tables.newest_read(source)
        if newest is None:
            raise NotReady("No revision of the source has been read.")
        now = self._table(source, newest, origin["table"])
        return FreshTable(
            table_id=table_id,
            source_id=source.id,
            revision=newest.ordinal,
            columns=tuple(origin["columns"]),
            rows=tuple(
                FreshRow(row, tuple(_value(now, row, name) for name in origin["columns"]))
                for row in origin["rows"]
            ),
        )

    def _linked(self, article: Article) -> list[dict[str, Any]]:
        document = self._log.document(self._log.head(article))
        return [table for table in table_nodes(document) if table["attrs"].get("origin")]

    def _source(self, article: Article, source_id: str) -> Source | None:
        source = self._session.get(Source, source_id)
        return source if source is not None and source.project_id == article.project_id else None

    def _table(
        self, source: Source, revision: SourceRevision | None, index: int
    ) -> SourceTable | None:
        """Table ``index`` of the revision, or ``None`` if there is no such revision or table."""
        if revision is None:
            return None
        key = (source.id, revision.ordinal)
        if key not in self._read:
            self._read[key] = self._tables.of(source, revision)
        found = self._read[key]
        return found[index] if index < len(found) else None

    def _link(self, article: Article, table: dict[str, Any]) -> TableLink:
        origin = table["attrs"]["origin"]
        rows, columns = tuple(origin["rows"]), tuple(origin["columns"])
        source = self._source(article, origin["sourceId"])
        if source is None:
            return TableLink(
                table_id=table["attrs"]["id"],
                source_id=origin["sourceId"],
                source_title=None,
                state=LinkState.SOURCE_REMOVED,
                rows=rows,
                columns=columns,
                changed_by_hand=(),
                stale=(),
                missing_rows=(),
                missing_columns=(),
            )
        was = self._table(
            source, self._tables.revision(source, origin["sourceRevision"]), origin["table"]
        )
        now = self._table(source, self._tables.newest_read(source), origin["table"])
        texts = table_texts(table)
        by_hand: list[CellPlace] = []
        stale: list[StaleCell] = []
        for row_index, row in enumerate(rows):
            for column_index, name in enumerate(columns):
                before, after = _value(was, row, name), _value(now, row, name)
                if before is not None and texts[row_index + 1][column_index] != before:
                    by_hand.append(CellPlace(row_index, column_index))
                if after != before:
                    stale.append(StaleCell(row_index, column_index, after))
        missing_rows = tuple(row for row in rows if now is None or row > len(now.rows))
        missing_columns = tuple(name for name in columns if now is None or name not in now.columns)
        return TableLink(
            table_id=table["attrs"]["id"],
            source_id=source.id,
            source_title=source.name,
            state=LinkState.OUT_OF_DATE if stale else LinkState.CURRENT,
            rows=rows,
            columns=columns,
            changed_by_hand=tuple(by_hand),
            stale=tuple(stale),
            missing_rows=missing_rows,
            missing_columns=missing_columns,
        )


def _value(table: SourceTable | None, row: int, column: str) -> str | None:
    return None if table is None else table.value(row, column)


__all__ = [
    "CellPlace",
    "FreshRow",
    "FreshTable",
    "LinkState",
    "StaleCell",
    "TableLink",
    "TableLinks",
]
