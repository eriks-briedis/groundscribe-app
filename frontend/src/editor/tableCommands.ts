/**
 * What the writer does to a table: put one in the article, add and remove rows and columns, set alignments,
 * delete it, and fill it again from its source.
 *
 * A table made from a source stays linked to it only while its rows and columns are the ones it took. Taking
 * a row or column out takes its entry out of `origin`; adding one, which the source has no value for, ends the
 * link. The limits are the document's: 12 columns and 100 data rows.
 */
import type { Editor } from '@tiptap/core';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';
import { Selection, TextSelection, type Transaction } from '@tiptap/pm/state';

import { carriedComments, dispatchAsStep } from './commands';
import { emptyParagraphJSON } from './tableDocument';
import { alignmentsOf, cellAt, cellPosition, columnCount, dataRowCount, rowPosition, tablesOf, type CellAt, type TableAt } from './tableModel';
import { MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, type Alignment, type TableOrigin } from './schema/table';
import type { NodeJSON } from './types';

export type Side = 'before' | 'after';

/** The cell the selection is in, with its table. */
export const selectedCell = (editor: Editor): CellAt | null => cellAt(editor.state.selection.$from);

/** Selects the text of a cell of the table now in the document at `at`, so that typing replaces it. */
export function selectCell(tr: Transaction, at: TableAt, row: number, column: number): Transaction {
  const table = tr.doc.nodeAt(at.pos);
  if (!table) return tr;
  const start = cellPosition({ table, pos: at.pos }, row, column) + 1;
  const cell = tr.doc.nodeAt(start - 1);
  return tr.setSelection(TextSelection.create(tr.doc, start, start + (cell?.content.size ?? 0)));
}

/**
 * Puts a table in the article after the block the caret is in, or in the place of that block when it is an empty
 * paragraph; a table that ends the article gets an empty paragraph after it, to write in. The caret goes to its
 * first cell.
 */
export function insertTable(editor: Editor, json: NodeJSON): void {
  const { state, view } = editor;
  const table = state.schema.nodeFromJSON(json);
  const { $to } = state.selection;
  const block = $to.depth === 0 ? null : $to.node(1);
  const replacing = block !== null && block.type.name === 'paragraph' && block.content.size === 0;
  const from = replacing ? $to.before(1) : $to.depth === 0 ? $to.pos : $to.after(1);
  const to = replacing ? $to.after(1) : from;
  const last = to === state.doc.content.size;
  const nodes = last ? [table, state.schema.nodeFromJSON(emptyParagraphJSON())] : [table];

  const tr = state.tr.replaceWith(from, to, nodes);
  view.dispatch(selectCell(tr, { table, pos: from }, 0, 0).scrollIntoView());
}

/** Brings the table into view, with the caret in its first cell. False when the document has no such table. */
export function scrollToTable(editor: Editor, tableId: string): boolean {
  const found = tablesOf(editor.state.doc).find(({ table }) => table.attrs.id === tableId);
  if (!found) return false;
  editor.view.dispatch(selectCell(editor.state.tr, found, 0, 0).scrollIntoView());
  return true;
}

export interface TableControls {
  /** Where the caret is: the header row is row 0. */
  row: number;
  column: number;
  /** The alignment of the caret's column. */
  alignment: Alignment | null;
  canAddRowBefore: boolean;
  canAddRowAfter: boolean;
  canAddColumn: boolean;
  canDeleteRow: boolean;
  canDeleteColumn: boolean;
  /** Whether adding a row or column would end the table's link to its source. */
  linked: boolean;
}

/** What the table controls offer for the caret's place, or `null` when it is not in a table. */
export function tableControls(editor: Editor): TableControls | null {
  const at = selectedCell(editor);
  if (!at) return null;
  const { table, row, column } = at;
  return {
    row,
    column,
    alignment: alignmentsOf(table)[column] ?? null,
    canAddRowBefore: row > 0 && dataRowCount(table) < MAX_TABLE_ROWS,
    canAddRowAfter: dataRowCount(table) < MAX_TABLE_ROWS,
    canAddColumn: columnCount(table) < MAX_TABLE_COLUMNS,
    canDeleteRow: row > 0,
    canDeleteColumn: columnCount(table) > 1,
    linked: table.attrs.origin !== null,
  };
}

/** Without the entry at `index`, in a list that has one for each row or column. */
const without = <Item>(items: readonly Item[], index: number): Item[] => items.filter((_, place) => place !== index);

/** Adds an empty row above or below the caret's row; the header row has none above it. Ends the link to a source. */
export function addRow(editor: Editor, side: Side): boolean {
  const at = selectedCell(editor);
  const controls = tableControls(editor);
  if (!at || !controls || !(side === 'before' ? controls.canAddRowBefore : controls.canAddRowAfter)) return false;
  const { schema, tr } = editor.state;
  const { tableCell, tableRow } = schema.nodes;
  if (!tableCell || !tableRow) return false;
  const row = tableRow.create(null, Array.from({ length: columnCount(at.table) }, () => tableCell.create()));
  const index = side === 'before' ? at.row : at.row + 1;
  tr.insert(rowPosition(at, index), row).setNodeAttribute(at.pos, 'origin', null);
  editor.view.dispatch(selectCell(tr, at, index, at.column).scrollIntoView());
  return true;
}

/** Adds an empty column left or right of the caret's. Ends the link to a source. */
export function addColumn(editor: Editor, side: Side): boolean {
  const at = selectedCell(editor);
  if (!at || !tableControls(editor)?.canAddColumn) return false;
  const { schema, tr } = editor.state;
  const index = side === 'before' ? at.column : at.column + 1;
  // From the last row back, so that what is inserted does not move where the rows above it are.
  for (let row = at.table.childCount - 1; row >= 0; row -= 1) {
    const type = row === 0 ? schema.nodes.tableHeader : schema.nodes.tableCell;
    const place = index < columnCount(at.table) ? cellPosition(at, row, index) : cellPosition(at, row, index - 1) + at.table.child(row).child(index - 1).nodeSize;
    if (type) tr.insert(place, type.create());
  }
  const alignments = alignmentsOf(at.table);
  alignments.splice(index, 0, null);
  tr.setNodeAttribute(at.pos, 'align', alignments).setNodeAttribute(at.pos, 'origin', null);
  editor.view.dispatch(selectCell(tr, at, at.row, index).scrollIntoView());
  return true;
}

/** Deletes the caret's row, except the header row. Its entry in the link to a source goes with it, and the link stays. */
export function deleteRow(editor: Editor): boolean {
  const at = selectedCell(editor);
  if (!at || !tableControls(editor)?.canDeleteRow) return false;
  const start = rowPosition(at, at.row);
  const tr = editor.state.tr.delete(start, start + at.table.child(at.row).nodeSize);
  const origin = at.table.attrs.origin as TableOrigin | null;
  if (origin) tr.setNodeAttribute(at.pos, 'origin', { ...origin, rows: without(origin.rows, at.row - 1) });
  editor.view.dispatch(selectCell(tr, at, Math.min(at.row, at.table.childCount - 2), at.column).scrollIntoView());
  return true;
}

/** Deletes the caret's column, unless it is the only one. Its entry in the link to a source goes with it, and the link stays. */
export function deleteColumn(editor: Editor): boolean {
  const at = selectedCell(editor);
  if (!at || !tableControls(editor)?.canDeleteColumn) return false;
  const tr = editor.state.tr;
  for (let row = at.table.childCount - 1; row >= 0; row -= 1) {
    const start = cellPosition(at, row, at.column);
    tr.delete(start, start + at.table.child(row).child(at.column).nodeSize);
  }
  tr.setNodeAttribute(at.pos, 'align', without(alignmentsOf(at.table), at.column));
  const origin = at.table.attrs.origin as TableOrigin | null;
  if (origin) tr.setNodeAttribute(at.pos, 'origin', { ...origin, columns: without(origin.columns, at.column) });
  editor.view.dispatch(selectCell(tr, at, at.row, Math.min(at.column, columnCount(at.table) - 2)).scrollIntoView());
  return true;
}

/** Aligns the caret's column; the alignment it has already is taken off again. */
export function alignColumn(editor: Editor, alignment: Alignment): boolean {
  const at = selectedCell(editor);
  if (!at) return false;
  const alignments = alignmentsOf(at.table);
  alignments[at.column] = alignments[at.column] === alignment ? null : alignment;
  editor.view.dispatch(editor.state.tr.setNodeAttribute(at.pos, 'align', alignments));
  return true;
}

/** Deletes the table the caret is in, and puts the caret where it was, at the start of what came after it. */
export function deleteTable(editor: Editor): boolean {
  const at = selectedCell(editor);
  if (!at) return false;
  const { state, view } = editor;
  const tr = state.tr.delete(at.pos, at.pos + at.table.nodeSize);
  // A document is never without a block.
  if (tr.doc.childCount === 0) tr.insert(0, state.schema.nodeFromJSON(emptyParagraphJSON()));
  view.dispatch(tr.setSelection(Selection.near(tr.doc.resolve(Math.min(at.pos, tr.doc.content.size)))).scrollIntoView());
  return true;
}

/** What the source now says, by the row numbers and column names of the table's link to it. */
export interface FreshTable {
  /** The ordinal of the source revision the values are read from. */
  revision: number;
  columns: readonly string[];
  /** The values of each row of the link, in order; `null` where the row or the column is gone from the source. */
  rows: readonly { row: number; cells: readonly (string | null)[] }[];
}

interface CellUpdate {
  /** The place of the cell's text. */
  from: number;
  to: number;
  value: string;
  /** Its place among the table's data rows and columns now. */
  row: number;
  column: number;
  /** The row number and column name of the source it is copied from, which stay with the cell when rows or columns around it are taken out. */
  sourceRow: number;
  sourceColumn: string;
}

export interface TableUpdate {
  /** The cells whose text is not what the source says, with where. The others are left as they are. */
  cells: readonly CellUpdate[];
}

function valueFor(origin: TableOrigin, fresh: FreshTable, dataRow: number, column: number): string | null {
  const wantedRow = origin.rows[dataRow];
  const wantedColumn = origin.columns[column];
  const known = fresh.rows.find(({ row }) => row === wantedRow);
  const index = wantedColumn === undefined ? -1 : fresh.columns.indexOf(wantedColumn);
  return known && index >= 0 ? (known.cells[index] ?? null) : null;
}

/** What taking the values of `fresh` into the table would change, or `null` when the document has no such table with a link. */
export function planTableUpdate(editor: Editor, tableId: string, fresh: FreshTable): TableUpdate | null {
  const found = tablesOf(editor.state.doc).find(({ table }) => table.attrs.id === tableId);
  const origin = found?.table.attrs.origin as TableOrigin | null | undefined;
  if (!found || !origin) return null;

  const cells: CellUpdate[] = [];
  found.table.forEach((row, _offset, rowIndex) => {
    if (rowIndex === 0) return;
    row.forEach((cell: ProseMirrorNode, _at, column) => {
      const value = valueFor(origin, fresh, rowIndex - 1, column);
      if (value === null || cell.textContent === value) return;
      const from = cellPosition(found, rowIndex, column) + 1;
      cells.push({ from, to: from + cell.content.size, value, row: rowIndex - 1, column, sourceRow: origin.rows[rowIndex - 1] ?? 0, sourceColumn: origin.columns[column] ?? '' });
    });
  });
  return { cells };
}

/**
 * Puts what the source says into the cells that differ, whoever last wrote them, and notes the source revision
 * the table was copied from now. One undo step. The comments that covered a cell's text stay on the new text.
 * False when the document has no such table with a link.
 */
export function updateTable(editor: Editor, tableId: string, fresh: FreshTable): boolean {
  const found = tablesOf(editor.state.doc).find(({ table }) => table.attrs.id === tableId);
  const origin = found?.table.attrs.origin as TableOrigin | null | undefined;
  const update = planTableUpdate(editor, tableId, fresh);
  if (!found || !origin || !update) return false;

  const tr = editor.state.tr;
  const { schema } = editor.state;
  // From the last cell back, so that a value of another length does not move the cells still to be changed.
  for (const { from, to, value } of [...update.cells].reverse()) {
    const comments = carriedComments(editor, from, to, []);
    tr.replaceWith(from, to, value === '' ? [] : [schema.text(value)]);
    for (const comment of comments) tr.addMark(from, tr.mapping.map(to), comment);
  }
  tr.setNodeAttribute(found.pos, 'origin', { ...origin, sourceRevision: fresh.revision });
  dispatchAsStep(editor.view, tr);
  return true;
}
