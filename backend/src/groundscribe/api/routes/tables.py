"""The tables of an article that were made from sources: where each stands, and what
the source says now.

Nothing here changes the article: the web app replaces the cells itself, when the writer asks.
Nothing here calls a model.
"""

from __future__ import annotations

from fastapi import APIRouter

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep
from groundscribe.api.project_access import owned_article
from groundscribe.api.table_schemas import (
    CellPlaceOut,
    FreshRowOut,
    FreshTableOut,
    StaleCellOut,
    TableLinkList,
    TableLinkOut,
)
from groundscribe.sources.table_links import TableLink, TableLinks

router = APIRouter(prefix="/projects/{project_id}/articles/{article_id}/tables", tags=["tables"])


@router.get("", operation_id="list_table_links")
def list_table_links(
    project_id: str,
    article_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> TableLinkList:
    """Each table of the saved article that has an origin, with whether its source has changed
    and which of its cells were changed by hand."""
    article = owned_article(session, project_id, article_id, user)
    return TableLinkList(
        tables=[_link_out(link) for link in TableLinks(session, runtime.blobs).of_article(article)]
    )


@router.get("/{table_id}/fresh", operation_id="get_fresh_table")
def get_fresh_table(
    table_id: str,
    project_id: str,
    article_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> FreshTableOut:
    """The values of the table's chosen rows and columns in the newest revision of its source
    that was read, and that revision's ordinal, for updating the table from its source."""
    article = owned_article(session, project_id, article_id, user)
    fresh = TableLinks(session, runtime.blobs).fresh(article, table_id)
    return FreshTableOut(
        table_id=fresh.table_id,
        source_id=fresh.source_id,
        revision=fresh.revision,
        columns=list(fresh.columns),
        rows=[FreshRowOut(row=row.row, cells=list(row.cells)) for row in fresh.rows],
    )


def _link_out(link: TableLink) -> TableLinkOut:
    return TableLinkOut(
        table_id=link.table_id,
        source_id=link.source_id,
        source_title=link.source_title,
        state=link.state,
        rows=list(link.rows),
        columns=list(link.columns),
        changed_by_hand=[
            CellPlaceOut(row_index=place.row_index, column_index=place.column_index)
            for place in link.changed_by_hand
        ],
        stale=[
            StaleCellOut(row_index=cell.row_index, column_index=cell.column_index, now=cell.now)
            for cell in link.stale
        ],
        missing_rows=list(link.missing_rows),
        missing_columns=list(link.missing_columns),
    )


__all__ = ["router"]
