"""The shapes the routes of a project's linked tables return."""

from __future__ import annotations

from pydantic import BaseModel

from groundscribe.sources.table_links import LinkState


class CellPlaceOut(BaseModel):
    """A cell of a table: its data row, and its column, both counted from 0."""

    row_index: int
    column_index: int


class StaleCellOut(CellPlaceOut):
    #: The value in the source today; null if the row or the column is gone from it.
    now: str | None


class TableLinkOut(BaseModel):
    """A table of the saved article that was made from a source, and how it stands."""

    table_id: str
    source_id: str
    #: Null once the source is removed.
    source_title: str | None
    state: LinkState
    #: The source's row numbers and column names the table was copied from, in its order.
    rows: list[int]
    columns: list[str]
    #: Cells whose text is not the value they were copied as.
    changed_by_hand: list[CellPlaceOut]
    #: Chosen cells whose value in the source is not the one they were copied as.
    stale: list[StaleCellOut]
    missing_rows: list[int]
    missing_columns: list[str]


class TableLinkList(BaseModel):
    tables: list[TableLinkOut]


class FreshRowOut(BaseModel):
    """A chosen row of the source: its number, and its values in the order of ``columns``."""

    row: int
    #: Null where the row or the column is gone from the source.
    cells: list[str | None]


class FreshTableOut(BaseModel):
    """What a table's chosen cells are in the source now, to update the table from."""

    table_id: str
    source_id: str
    #: The ordinal of the source's revision these values are from.
    revision: int
    columns: list[str]
    rows: list[FreshRowOut]


__all__ = [
    "CellPlaceOut",
    "FreshRowOut",
    "FreshTableOut",
    "StaleCellOut",
    "TableLinkList",
    "TableLinkOut",
]
