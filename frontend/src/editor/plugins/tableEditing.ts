/**
 * How a table is edited, and what keeps it a table the document format accepts.
 *
 * The schema alone would let a keystroke or a paste make a row shorter than the others, or two header rows, or a
 * cell with two lines, and the server refuses such a document. So:
 * - Tab and Shift+Tab move between cells and Enter moves down a column, where Enter would otherwise split the
 *   cell and Shift+Enter would break its line;
 * - Backspace and Delete never join one cell to another, and with a selection over several cells they empty
 *   what is selected in each; so does cutting such a selection, and typing over it puts the text in the first;
 * - a change that leaves a table in a shape the format does not accept does not happen;
 * - the alignments and the link to a source of a table are kept as long as its columns and rows;
 * - a paste into or of a table is made to fit, and a copy of part of one is text (`tableClipboard.ts`).
 *
 * A column's alignment is drawn on its cells with `data-align`, since a cell does not know its column.
 */
import { Extension } from '@tiptap/core';
import { Selection, TextSelection, Plugin, PluginKey, type EditorState, type Transaction } from '@tiptap/pm/state';
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view';
import type { Node as ProseMirrorNode, ResolvedPos } from '@tiptap/pm/model';

import { emptyParagraphJSON } from '../tableDocument';
import { selectCell } from '../tableCommands';
import { alignmentsOf, cellAt, columnCount, dataRowCount, isValidTable, tablesOf } from '../tableModel';
import type { TableOrigin } from '../schema/table';
import { copiedSlice, fitSlice } from './tableClipboard';

const tableEditingKey = new PluginKey<DecorationSet>('tableEditing');

function alignmentsDrawn(doc: ProseMirrorNode): DecorationSet {
  const decorations: Decoration[] = [];
  for (const { table, pos } of tablesOf(doc)) {
    const alignments = alignmentsOf(table);
    table.forEach((row, rowOffset) => {
      row.forEach((cell, cellOffset, column) => {
        const alignment = alignments[column];
        if (!alignment) return;
        const from = pos + 1 + rowOffset + 1 + cellOffset;
        decorations.push(Decoration.node(from, from + cell.nodeSize, { 'data-align': alignment }));
      });
    });
  }
  return DecorationSet.create(doc, decorations);
}

/** Moves to the cell `step` cells on in reading order, and selects its text. False at the first and the last cell. */
function moveBy(state: EditorState, step: 1 | -1): Transaction | null {
  const at = cellAt(state.selection.$from);
  if (!at) return null;
  const width = columnCount(at.table);
  const index = at.row * width + at.column + step;
  if (index < 0 || index >= at.table.childCount * width) return null;
  return selectCell(state.tr, at, Math.floor(index / width), index % width).scrollIntoView();
}

/** Moves down to the cell below, or from the last row to what follows the table, which gets a paragraph if nothing can hold a caret. */
function moveDown(state: EditorState): Transaction | null {
  const at = cellAt(state.selection.$from);
  if (!at) return null;
  if (at.row < at.table.childCount - 1) return selectCell(state.tr, at, at.row + 1, at.column).scrollIntoView();
  const after = at.pos + at.table.nodeSize;
  const next = Selection.findFrom(state.doc.resolve(after), 1, true);
  if (next) return state.tr.setSelection(next).scrollIntoView();
  const tr = state.tr.insert(after, state.schema.nodeFromJSON(emptyParagraphJSON()));
  return tr.setSelection(TextSelection.create(tr.doc, after + 1)).scrollIntoView();
}

/** Whether the range runs over more than one cell of one table. */
function spansCells($from: ResolvedPos, $to: ResolvedPos): boolean {
  const start = cellAt($from);
  const end = cellAt($to);
  return start !== null && end !== null && start.pos === end.pos && !$from.sameParent($to);
}

/** Empties what is selected in each cell of the range, which no cell is joined to another by, and leaves the caret where it began. */
function emptyCells(state: EditorState, from: number, to: number): Transaction {
  const tr = state.tr;
  const ranges: [number, number][] = [];
  state.doc.nodesBetween(from, to, (node, pos) => {
    if (!node.isTextblock) return true;
    ranges.push([Math.max(pos + 1, from), Math.min(pos + 1 + node.content.size, to)]);
    return false;
  });
  // From the last cell back, so that what is deleted does not move the cells still to be emptied.
  for (const [start, end] of ranges.reverse()) tr.delete(start, end);
  return tr.setSelection(TextSelection.create(tr.doc, tr.mapping.map(from)));
}

/**
 * What Backspace and Delete do in a table. Within one cell they are the usual, except that they stop at its
 * ends. Over several cells of one table they empty what is selected in each of them. A selection that is only
 * partly in a table is left alone: deleting it would join what is in the table to what is not.
 */
function deleteInCells(state: EditorState, key: 'Backspace' | 'Delete'): Transaction | true | null {
  const { $from, $to, empty } = state.selection;
  const start = cellAt($from);
  const end = cellAt($to);
  if (!start && !end) return null;
  if (!start || !end) return true;
  if (empty) {
    const atEdge = key === 'Backspace' ? $from.parentOffset === 0 : $from.parentOffset === $from.parent.content.size;
    return atEdge ? true : null;
  }
  if (start.pos !== end.pos) return true;
  return spansCells($from, $to) ? emptyCells(state, $from.pos, $to.pos) : null;
}

/**
 * Cutting a selection over several cells: the selection is copied as for any cut, and each cell is emptied of what
 * was selected, which deleting the selection as a whole would not do, since it would join the cells.
 */
function cutOverCells(view: EditorView, event: Event): boolean {
  const { selection } = view.state;
  const { clipboardData } = event as ClipboardEvent;
  if (selection.empty || !clipboardData || !spansCells(selection.$from, selection.$to)) return false;
  const { dom, text } = view.serializeForClipboard(selection.content());
  event.preventDefault();
  clipboardData.clearData();
  clipboardData.setData('text/html', dom.innerHTML);
  clipboardData.setData('text/plain', text);
  view.dispatch(emptyCells(view.state, selection.from, selection.to).scrollIntoView().setMeta('uiEvent', 'cut'));
  return true;
}

/** Typing over a selection that runs over several cells: what is selected is emptied in each, and the text goes where the selection began. */
function typeOverCells(view: EditorView, from: number, to: number, text: string): boolean {
  if (!spansCells(view.state.doc.resolve(from), view.state.doc.resolve(to))) return false;
  const tr = emptyCells(view.state, from, to);
  view.dispatch(tr.insertText(text, tr.mapping.map(from)).scrollIntoView());
  return true;
}

/** Gives a table the alignments and link that fit it: one alignment for each column, and an origin of its size or none. */
function repaired(tr: Transaction): void {
  for (const { table, pos } of tablesOf(tr.doc)) {
    const alignments = table.attrs.align as unknown[] | null;
    if (!Array.isArray(alignments) || alignments.length !== columnCount(table)) tr.setNodeAttribute(pos, 'align', alignmentsOf(table));
    const origin = table.attrs.origin as TableOrigin | null;
    // The source has no value for a cell that is not one of the rows and columns the table took.
    if (origin && (origin.columns.length !== columnCount(table) || origin.rows.length !== dataRowCount(table))) tr.setNodeAttribute(pos, 'origin', null);
  }
}

export const TableEditing = Extension.create({
  name: 'tableEditing',
  // Before the keys of lists and hard breaks, which would act on a cell as they do on a paragraph.
  priority: 200,

  addKeyboardShortcuts() {
    const run = (action: (state: EditorState) => Transaction | true | null) => () => {
      const { state, view } = this.editor;
      const result = action(state);
      if (result === null) return false;
      if (result !== true) view.dispatch(result);
      return true;
    };
    const inCell = (state: EditorState) => (cellAt(state.selection.$from) ? true : null);
    return {
      Tab: run((state) => moveBy(state, 1)),
      'Shift-Tab': run((state) => moveBy(state, -1)),
      Enter: run(moveDown),
      // A cell is one line: it has no line break to make.
      'Shift-Enter': run(inCell),
      'Mod-Enter': run(inCell),
      Backspace: run((state) => deleteInCells(state, 'Backspace')),
      Delete: run((state) => deleteInCells(state, 'Delete')),
    };
  },

  addProseMirrorPlugins() {
    return [
      new Plugin<DecorationSet>({
        key: tableEditingKey,
        state: {
          init: (_config, state) => alignmentsDrawn(state.doc),
          apply: (transaction, previous) => (transaction.docChanged ? alignmentsDrawn(transaction.doc) : previous),
        },
        props: {
          decorations: (state) => tableEditingKey.getState(state),
          transformPasted: (slice, view) => fitSlice(slice, view.state.selection.$from),
          transformCopied: (slice, view) => copiedSlice(slice, view.state.selection),
          handleDOMEvents: { cut: cutOverCells },
          handleTextInput: typeOverCells,
        },
        // A change that leaves a table the format would refuse does not happen.
        filterTransaction: (transaction) => !transaction.docChanged || tablesOf(transaction.doc).every(({ table }) => isValidTable(table)),
        appendTransaction(transactions, _before, state) {
          if (!transactions.some((transaction) => transaction.docChanged)) return null;
          const tr = state.tr;
          repaired(tr);
          return tr.docChanged ? tr : null;
        },
      }),
    ];
  },
});
