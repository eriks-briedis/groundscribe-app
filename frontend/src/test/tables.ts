/** Tables of sources, and the tables of an article made from them, as the backend answers with them. */
import type { FreshTable, SourceRow, SourceTable, SourceTablePage, TableLink } from '@/api/tables';

import type { RecordedRequest } from './backend';

export function sourceTable(overrides: Partial<SourceTable> = {}): SourceTable {
  return { index: 0, label: 'results.csv', columns: ['Suite', 'Passed', 'Failed', 'Seconds', 'Notes'], row_count: 4, ...overrides };
}

/** The rows of a table, numbered from 1 as the source numbers them. */
export function sourceRows(...rows: readonly (readonly string[])[]): SourceRow[] {
  return rows.map((cells, index) => ({ row: index + 1, cells: [...cells] }));
}

/** The rows the CSV in these tests holds. */
export const RESULTS: readonly (readonly string[])[] = [
  ['retrieval-v1', '5', '5', '41.5', 'baseline'],
  ['retrieval-v2', '6', '4', '38.0', 'reranker off'],
  ['retrieval-v3', '10', '0', '52.25', ''],
  ['retrieval-v4', '8', '2', '9.5', 'flaky'],
];

/** The answer to a request for a page of a table's rows, cut the way the server cuts it. */
export function pagedTable(table: SourceTable, rows: readonly SourceRow[], revision = 1) {
  return (request: RecordedRequest): SourceTablePage => {
    const offset = Number(request.query.get('offset') ?? 0);
    const limit = Number(request.query.get('limit') ?? 100);
    return { columns: table.columns, rows: rows.slice(offset, offset + limit), row_count: rows.length, revision };
  };
}

export function tableLink(overrides: Partial<TableLink> = {}): TableLink {
  return {
    table_id: 't-1',
    source_id: 's-1',
    source_title: 'results.csv',
    state: 'current',
    rows: [2, 3],
    columns: ['Suite', 'Passed'],
    changed_by_hand: [],
    stale: [],
    missing_rows: [],
    missing_columns: [],
    ...overrides,
  };
}

export function freshTable(overrides: Partial<FreshTable> = {}): FreshTable {
  return {
    table_id: 't-1',
    source_id: 's-1',
    revision: 2,
    columns: ['Suite', 'Passed'],
    rows: [
      { row: 2, cells: ['retrieval-v2', '7'] },
      { row: 3, cells: ['retrieval-v3', '10'] },
    ],
    ...overrides,
  };
}
