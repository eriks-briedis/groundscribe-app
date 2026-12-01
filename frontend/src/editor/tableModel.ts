/**
 * What a table is, read from the document: where its cells are, whether it is a table the document format
 * accepts, and how a link to a source says which rows it took.
 *
 * Rows and columns are counted from 0, the header row being row 0, as the cells' places are in the
 * document; the source's own row numbers are another thing (`TableOrigin.rows`).
 */
import type { Node as ProseMirrorNode, ResolvedPos } from '@tiptap/pm/model';

import { MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, type Alignment } from './schema/table';

export const columnCount = (table: ProseMirrorNode): number => table.firstChild?.childCount ?? 0;

/** The rows below the header. */
export const dataRowCount = (table: ProseMirrorNode): number => Math.max(table.childCount - 1, 0);

/** The table's alignments, one for each column: what it says, cut or filled up with `null` to its width. */
export function alignmentsOf(table: ProseMirrorNode): (Alignment | null)[] {
  const said = (table.attrs.align as (Alignment | null)[] | null) ?? [];
  return Array.from({ length: columnCount(table) }, (_, column) => said[column] ?? null);
}

/**
 * Whether the table is one the document format accepts: a header row of header cells and then rows of cells,
 * all as wide as the first, within the limits. The schema allows more than this.
 */
export function isValidTable(table: ProseMirrorNode): boolean {
  const width = columnCount(table);
  if (width < 1 || width > MAX_TABLE_COLUMNS || dataRowCount(table) > MAX_TABLE_ROWS) return false;
  return table.children.every((row, index) => {
    const wanted = index === 0 ? 'tableHeader' : 'tableCell';
    return row.childCount === width && row.children.every((cell) => cell.type.name === wanted);
  });
}

export interface TableAt {
  table: ProseMirrorNode;
  /** The position before the table. */
  pos: number;
}

/** The tables of the document, which stand at its top level. */
export function tablesOf(doc: ProseMirrorNode): TableAt[] {
  const found: TableAt[] = [];
  doc.forEach((child, offset) => {
    if (child.type.name === 'table') found.push({ table: child, pos: offset });
  });
  return found;
}

export interface CellAt extends TableAt {
  row: number;
  column: number;
}

/** The cell a position is inside, with its table; `null` anywhere else. */
export function cellAt($pos: ResolvedPos): CellAt | null {
  for (let depth = $pos.depth; depth >= 2; depth -= 1) {
    if ($pos.node(depth - 2).type.name === 'table') {
      return { table: $pos.node(depth - 2), pos: $pos.before(depth - 2), row: $pos.index(depth - 2), column: $pos.index(depth - 1) };
    }
  }
  return null;
}

/** Whether the range is inside a table, or takes one in: what an edit offered by a model may not touch. */
export function touchesTable(doc: ProseMirrorNode, from: number, to: number): boolean {
  let found = cellAt(doc.resolve(from)) !== null;
  doc.nodesBetween(from, to, (node) => {
    if (node.type.name === 'table') found = true;
    return !found;
  });
  return found;
}

/** The position before a row of a table; for the row after the last, where a new row would go. */
export function rowPosition({ table, pos }: TableAt, row: number): number {
  let at = pos + 1;
  for (let before = 0; before < row; before += 1) at += table.child(before).nodeSize;
  return at;
}

/** The position before a cell of a table. */
export function cellPosition(at: TableAt, row: number, column: number): number {
  const rowNode = at.table.child(row);
  let position = rowPosition(at, row) + 1;
  for (let before = 0; before < column; before += 1) position += rowNode.child(before).nodeSize;
  return position;
}

/** How a link says which rows of the source it took: "rows 2 to 11", "row 4", or how many when they are not one run. */
export function describeRows(rows: readonly number[]): string {
  if (rows.length === 0) return 'no rows';
  const first = Math.min(...rows);
  const last = Math.max(...rows);
  if (rows.length === 1) return `row ${first}`;
  if (last - first + 1 === rows.length && new Set(rows).size === rows.length) return `rows ${first} to ${last}`;
  return `${rows.length} rows`;
}
