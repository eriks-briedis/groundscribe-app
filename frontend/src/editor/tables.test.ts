import type { Editor } from '@tiptap/core';
import { TextSelection } from '@tiptap/pm/state';
import { describe, expect, it } from 'vitest';

import { anchorFromRange, extractAnnotations } from './anchors';
import { addComment, replaceAnchor, replaceBlocks, replaceProposal } from './commands';
import { documentFromJSON, documentToJSON } from './schema/schema';
import {
  addColumn,
  addRow,
  alignColumn,
  deleteColumn,
  deleteRow,
  deleteTable,
  insertTable,
  planTableUpdate,
  scrollToTable,
  tableControls,
  updateTable,
} from './tableCommands';
import { emptyTableJSON, tableJSON } from './tableDocument';
import { blockIds, copySelection, createTestEditor, cutSelection, doc, paragraph, pasteHtml, pasteText, placeCaret, press, rangeOf, select, table, text, type } from './testing';
import type { DocumentJSON, NodeJSON } from './types';

const ORIGIN = { sourceId: 's1', sourceRevision: 1, table: 0, columns: ['Suite', 'Passed'], rows: [2, 5] };

const results = (attrs: Record<string, unknown> = {}) =>
  table('t', ['Suite', 'Passed'], [['v2', '6 of 10'], ['v3', '10 of 10']], attrs);

const linked = () => results({ origin: ORIGIN });

/** Puts the caret in the cell with this id. */
function inCell(editor: Editor, cellId: string, offset = 0): void {
  let found = -1;
  editor.state.doc.descendants((node, pos) => {
    if (node.attrs.id === cellId) found = pos + 1;
    return found < 0;
  });
  if (found < 0) throw new Error(`No cell ${cellId}`);
  placeCaret(editor, found + offset);
}

/** The text of each cell, row by row. */
function cells(editor: Editor, index = 0): string[][] {
  const tables: string[][][] = [];
  editor.state.doc.forEach((node) => {
    if (node.type.name === 'table') tables.push(node.children.map((row) => row.children.map((cell) => cell.textContent)));
  });
  return tables[index] ?? [];
}

const tableAttrs = (editor: Editor, index = 0) => {
  const tables: Record<string, unknown>[] = [];
  editor.state.doc.forEach((node) => {
    if (node.type.name === 'table') tables.push(node.attrs);
  });
  return tables[index] ?? {};
};

/** The caret at the end of the last paragraph, which is the one after the table. */
function endOfArticle(editor: Editor): void {
  select(editor, 'Done.');
  placeCaret(editor, editor.state.selection.to);
}

const tableAttrsOf = (document: ReturnType<typeof documentFromJSON>) => document.child(1).attrs;

const withTable = (...content: NodeJSON[]): DocumentJSON => doc(paragraph('intro', text('Results.')), ...content, paragraph('outro', text('Done.')));

const ALIGNED = { align: [null, null], origin: null };

describe('a table in the document', () => {
  it('is read and written as the stored form says, with its alignments given for every column', () => {
    const stored = withTable({ ...results(), attrs: { id: 't' } });
    expect(documentToJSON(documentFromJSON(stored))).toEqual(withTable({ ...results(), attrs: { id: 't', ...ALIGNED } }));
  });

  it('keeps the link to its source and what is aligned', () => {
    const stored = withTable(results({ origin: ORIGIN, align: ['left', 'right'] }));
    expect(createTestEditor(stored).getJSON()).toEqual(stored);
  });

  it('gives its cells ids like any text block, and the ids stay with the cells', () => {
    const editor = createTestEditor(withTable(results()));
    expect(blockIds(editor)).toEqual(['intro', 'th0', 'th1', 'tr1c0', 'tr1c1', 'tr2c0', 'tr2c1', 'outro']);
  });

  it('gives a copy of a table, which arrives with the ids of the original, ids of its own', () => {
    const editor = createTestEditor(withTable(results()));
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, rangeOf(editor, 'Suite').from, rangeOf(editor, '10 of 10').to)));
    const html = copySelection(editor);
    endOfArticle(editor);
    pasteHtml(editor, html);
    const ids: string[] = [];
    editor.state.doc.descendants((node) => {
      if (typeof node.attrs.id === 'string') ids.push(node.attrs.id);
      return true;
    });
    expect(editor.state.doc.children.filter((node) => node.type.name === 'table')).toHaveLength(2);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('is a text block in each cell, so an anchor and a comment work there', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, '6 of 10');
    expect(addComment(editor, 'm1')).toBe(true);
    expect(extractAnnotations(editor.state.doc)).toEqual([{ id: 'm1', kind: 'comment', blockId: 'tr1c1', start: 0, end: 7, text: '6 of 10' }]);
  });

  it('is drawn as a table whose header cells say they head a column, with each column aligned as it says', () => {
    const editor = createTestEditor(withTable(results({ align: ['left', 'right'] })));
    const drawn = editor.view.dom;
    expect(drawn.querySelectorAll('table')).toHaveLength(1);
    expect([...drawn.querySelectorAll('th')].map((header) => header.getAttribute('scope'))).toEqual(['col', 'col']);
    expect([...drawn.querySelectorAll('td')].map((cell) => cell.getAttribute('data-align'))).toEqual(['left', 'right', 'left', 'right']);
    expect(drawn.querySelector('.table-box > table')).not.toBeNull();
  });

  it('cannot be inside a quotation or a list item', () => {
    expect(() => documentFromJSON(doc({ type: 'blockquote', content: [results()] }))).toThrow();
    expect(() => documentFromJSON(doc({ type: 'bulletList', content: [{ type: 'listItem', content: [paragraph('p'), results()] }] }))).toThrow();
  });

  it('cannot hold a hard break, a block or a claim in a cell', () => {
    const inCell = (...content: NodeJSON[]) => withTable({ ...table('t', ['A']), content: [{ type: 'tableRow', content: [{ type: 'tableHeader', attrs: { id: 'h' }, content }] }] });
    expect(() => documentFromJSON(inCell({ type: 'hardBreak' }))).toThrow();
    expect(() => documentFromJSON(inCell({ type: 'paragraph' }))).toThrow();
    expect(() => documentFromJSON(inCell(text('A', { type: 'claim', attrs: { claimId: 'c1' } })))).toThrow();
    expect(() => documentFromJSON(inCell(text('A', { type: 'comment', attrs: { commentId: 'm1' } })))).not.toThrow();
  });
});

describe('insertTable', () => {
  it('puts the table after the block the caret is in, with the caret in its first cell', () => {
    const editor = createTestEditor(doc(paragraph('a', text('One.')), paragraph('b', text('Two.'))));
    placeCaret(editor, 2);
    insertTable(editor, tableJSON({ header: ['X', 'Y'], rows: [['1', '2']] }));
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph', 'table', 'paragraph']);
    expect(cells(editor)).toEqual([['X', 'Y'], ['1', '2']]);
    expect(editor.state.selection.$from.parent.textContent).toBe('X');
  });

  it('takes the place of an empty paragraph, and leaves one after a table that ends the article', () => {
    const editor = createTestEditor(doc(paragraph('a', text('One.')), paragraph('b')));
    placeCaret(editor, editor.state.doc.content.size - 1);
    insertTable(editor, emptyTableJSON());
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph', 'table', 'paragraph']);
    expect(cells(editor)).toEqual([['', '', ''], ['', '', ''], ['', '', '']]);
  });

  it('goes after a list, not into it', () => {
    const editor = createTestEditor(
      doc({ type: 'bulletList', content: [{ type: 'listItem', content: [paragraph('p', text('Item'))] }] }, paragraph('b', text('Two.'))),
    );
    placeCaret(editor, 5);
    insertTable(editor, emptyTableJSON());
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['bulletList', 'table', 'paragraph']);
  });

  it('is one step to undo', () => {
    const editor = createTestEditor(doc(paragraph('a', text('One.'))));
    insertTable(editor, emptyTableJSON());
    expect(editor.commands.undo()).toBe(true);
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph']);
  });

  it('can be found again by its id', () => {
    const editor = createTestEditor(withTable(results()));
    expect(scrollToTable(editor, 't')).toBe(true);
    expect(editor.state.selection.$from.parent.textContent).toBe('Suite');
    expect(scrollToTable(editor, 'missing')).toBe(false);
  });
});

describe('table controls', () => {
  it('say what is possible where the caret is, and nothing outside a table', () => {
    const editor = createTestEditor(withTable(results()));
    placeCaret(editor, 2);
    expect(tableControls(editor)).toBeNull();
    select(editor, 'Suite');
    expect(tableControls(editor)).toMatchObject({ row: 0, column: 0, canAddRowBefore: false, canAddRowAfter: true, canDeleteRow: false, canDeleteColumn: true });
    select(editor, '10 of 10');
    expect(tableControls(editor)).toMatchObject({ row: 2, column: 1, canAddRowBefore: true, canDeleteRow: true, linked: false });
  });

  it('do not offer a row or a column past the limits', () => {
    const wide = table('w', Array.from({ length: 12 }, (_, column) => `c${column}`));
    const long = table('l', ['A'], Array.from({ length: 100 }, () => ['x']));
    const editor = createTestEditor(doc(wide, long));
    inCell(editor, 'wh0');
    expect(tableControls(editor)).toMatchObject({ canAddColumn: false, canAddRowAfter: true });
    expect(addColumn(editor, 'after')).toBe(false);
    inCell(editor, 'lr1c0');
    expect(tableControls(editor)).toMatchObject({ canAddRowAfter: false, canAddRowBefore: false, canAddColumn: true });
    expect(addRow(editor, 'after')).toBe(false);
  });
});

describe('adding and deleting rows and columns', () => {
  it('adds a row of empty cells below or above the caret, and ends the link to the source', () => {
    const editor = createTestEditor(withTable(linked()));
    select(editor, 'v2');
    expect(addRow(editor, 'after')).toBe(true);
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 of 10'], ['', ''], ['v3', '10 of 10']]);
    expect(tableAttrs(editor).origin).toBeNull();
    select(editor, 'v3');
    addRow(editor, 'before');
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 of 10'], ['', ''], ['', ''], ['v3', '10 of 10']]);
  });

  it('gives the new cells ids, and keeps the others', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'v2');
    addRow(editor, 'after');
    const ids = blockIds(editor);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids).toContain('tr1c0');
    expect(ids.every((id) => typeof id === 'string' && id.length > 0)).toBe(true);
  });

  it('adds a row under the header, and none above it', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'Suite');
    expect(addRow(editor, 'before')).toBe(false);
    expect(addRow(editor, 'after')).toBe(true);
    expect(cells(editor)[1]).toEqual(['', '']);
  });

  it('adds a column beside the caret, a header cell in the header row, and ends the link', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN, align: ['left', 'right'] })));
    select(editor, 'Suite');
    expect(addColumn(editor, 'after')).toBe(true);
    expect(cells(editor)).toEqual([['Suite', '', 'Passed'], ['v2', '', '6 of 10'], ['v3', '', '10 of 10']]);
    expect(tableAttrs(editor)).toMatchObject({ align: ['left', null, 'right'], origin: null });
    const header = editor.state.doc.child(1).child(0);
    expect(header.children.map((cell) => cell.type.name)).toEqual(['tableHeader', 'tableHeader', 'tableHeader']);
    select(editor, 'Passed');
    addColumn(editor, 'before');
    expect(cells(editor)[0]).toEqual(['Suite', '', '', 'Passed']);
  });

  it('deletes a row, takes its entry out of the link and keeps the link', () => {
    const editor = createTestEditor(withTable(linked()));
    select(editor, 'v2');
    expect(deleteRow(editor)).toBe(true);
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v3', '10 of 10']]);
    expect(tableAttrs(editor).origin).toEqual({ ...ORIGIN, rows: [5] });
    expect(editor.state.selection.$from.parent.textContent).toBe('v3');
  });

  it('does not delete the header row', () => {
    const editor = createTestEditor(withTable(linked()));
    select(editor, 'Suite');
    expect(deleteRow(editor)).toBe(false);
    expect(cells(editor)).toHaveLength(3);
  });

  it('deletes a column, takes its alignment and its entry out of the link and keeps the link', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN, align: ['left', 'right'] })));
    select(editor, '6 of 10');
    expect(deleteColumn(editor)).toBe(true);
    expect(cells(editor)).toEqual([['Suite'], ['v2'], ['v3']]);
    expect(tableAttrs(editor)).toMatchObject({ align: ['left'], origin: { ...ORIGIN, columns: ['Suite'] } });
    expect(deleteColumn(editor)).toBe(false);
  });

  it('keeps a comment on a cell that stays, and undoes each change in one step', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, '10 of 10');
    addComment(editor, 'm1');
    select(editor, 'v2');
    deleteRow(editor);
    expect(extractAnnotations(editor.state.doc)[0]).toMatchObject({ id: 'm1', blockId: 'tr2c1', text: '10 of 10' });
    editor.commands.undo();
    expect(cells(editor)).toHaveLength(3);
  });

  it('sets the alignment of a column, and clears it when it is set again', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, '6 of 10');
    expect(alignColumn(editor, 'right')).toBe(true);
    expect(tableAttrs(editor).align).toEqual([null, 'right']);
    expect(tableControls(editor)?.alignment).toBe('right');
    expect(editor.view.dom.querySelectorAll('[data-align="right"]')).toHaveLength(3);
    alignColumn(editor, 'right');
    expect(tableAttrs(editor).align).toEqual([null, null]);
    expect(editor.view.dom.querySelector('td[data-align]')).toBeNull();
  });

  it('deletes the table and leaves the caret in what is left', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'v2');
    expect(deleteTable(editor)).toBe(true);
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph', 'paragraph']);
    expect(editor.state.selection.$from.parent.textContent).toBe('Done.');
  });

  it('leaves a paragraph when the table was all there was', () => {
    const editor = createTestEditor(doc(results()));
    select(editor, 'v2');
    deleteTable(editor);
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph']);
  });
});

describe('the keyboard in a table', () => {
  it('moves between cells with Tab and Shift+Tab, selecting the text of the cell it lands on', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'Suite');
    expect(press(editor, 'Tab')).toBe(true);
    expect(editor.state.selection.$from.parent.textContent).toBe('Passed');
    press(editor, 'Tab');
    expect(editor.state.doc.textBetween(editor.state.selection.from, editor.state.selection.to)).toBe('v2');
    press(editor, 'Tab', { shift: true });
    expect(editor.state.doc.textBetween(editor.state.selection.from, editor.state.selection.to)).toBe('Passed');
  });

  it('leaves Tab to the page before the first cell and after the last', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'Suite');
    expect(press(editor, 'Tab', { shift: true })).toBe(false);
    select(editor, '10 of 10');
    expect(press(editor, 'Tab')).toBe(false);
  });

  it('leaves Tab alone outside a table', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'Results');
    expect(press(editor, 'Tab')).toBe(false);
  });

  it('moves Enter down the column instead of splitting the cell, and out of the table from its last row', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'Suite');
    press(editor, 'Enter');
    expect(editor.state.selection.$from.parent.textContent).toBe('v2');
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 of 10'], ['v3', '10 of 10']]);
    select(editor, '10 of 10');
    press(editor, 'Enter');
    expect(editor.state.selection.$from.parent.textContent).toBe('Done.');
  });

  it('makes a paragraph after a table that ends the article when Enter leaves it', () => {
    const editor = createTestEditor(doc(results()));
    select(editor, '10 of 10');
    press(editor, 'Enter');
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['table', 'paragraph']);
    expect(editor.state.selection.$from.parent.type.name).toBe('paragraph');
  });

  it('makes no line break and no second paragraph in a cell', () => {
    const editor = createTestEditor(withTable(results({ align: [null, null] })));
    select(editor, 'v2');
    placeCaret(editor, editor.state.selection.to);
    expect(press(editor, 'Enter', { shift: true })).toBe(true);
    expect(press(editor, 'Enter', { mod: true })).toBe(true);
    expect(editor.getJSON()).toEqual(withTable(results({ align: [null, null] })));
  });

  it('does not join a cell to the one before it with Backspace, or to the one after it with Delete', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, '6 of 10');
    placeCaret(editor, editor.state.selection.from);
    expect(press(editor, 'Backspace')).toBe(true);
    select(editor, 'v2');
    placeCaret(editor, editor.state.selection.to);
    expect(press(editor, 'Delete')).toBe(true);
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 of 10'], ['v3', '10 of 10']]);
  });

  it('deletes within a cell as usual', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'v2');
    placeCaret(editor, editor.state.selection.to);
    // The browser deletes the character itself.
    expect(press(editor, 'Backspace')).toBe(false);
    type(editor, '4');
    expect(cells(editor)[1]?.[0]).toBe('v24');
  });

  it('empties what is selected in each cell when a selection runs over several, and joins none', () => {
    const editor = createTestEditor(withTable(results()));
    const from = rangeOf(editor, '6 of 10').from + 2;
    const to = rangeOf(editor, 'v3').from + 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, from, to)));
    expect(press(editor, 'Backspace')).toBe(true);
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 '], ['3', '10 of 10']]);
  });

  it('puts what is selected over several cells on the clipboard when it is cut, and empties each cell of it', () => {
    const editor = createTestEditor(withTable(results()));
    const from = rangeOf(editor, '6 of 10').from + 2;
    const to = rangeOf(editor, 'v3').from + 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, from, to)));
    const clipboard = cutSelection(editor);
    expect(clipboard['text/plain']).toContain('of 10');
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 '], ['3', '10 of 10']]);
    expect(editor.state.selection.empty).toBe(true);
  });

  it('cuts within one cell as usual', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'of 10');
    cutSelection(editor);
    expect(cells(editor)[1]).toEqual(['v2', '6 ']);
  });

  it('types over a selection that runs over several cells by emptying each, and typing in the first', () => {
    const editor = createTestEditor(withTable(results()));
    const from = rangeOf(editor, '6 of 10').from + 2;
    const to = rangeOf(editor, 'v3').from + 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, from, to)));
    type(editor, 'X');
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 X'], ['3', '10 of 10']]);
    type(editor, 'Y');
    expect(cells(editor)[1]).toEqual(['v2', '6 XY']);
  });

  it('does nothing with a selection that begins in a table and ends outside it', () => {
    const editor = createTestEditor(withTable(results({ align: [null, null] })));
    const from = rangeOf(editor, '10 of 10').from + 2;
    const to = rangeOf(editor, 'Done').from + 2;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, from, to)));
    expect(press(editor, 'Backspace')).toBe(true);
    expect(editor.getJSON()).toEqual(withTable(results({ align: [null, null] })));
  });
});

describe('a change that would break the table', () => {
  /** The position before the row whose first cell has this id. */
  function rowOf(editor: Editor, firstCellId: string): number {
    let found = -1;
    editor.state.doc.descendants((node, pos) => {
      if (node.type.name === 'tableRow' && node.firstChild?.attrs.id === firstCellId) found = pos;
      return found < 0;
    });
    return found;
  }

  it('does not happen: a row cannot be made shorter than the others', () => {
    const editor = createTestEditor(withTable(results({ align: [null, null] })));
    const row = rowOf(editor, 'tr1c0');
    editor.view.dispatch(editor.state.tr.delete(row + 1, row + 1 + (editor.state.doc.nodeAt(row + 1)?.nodeSize ?? 0)));
    expect(editor.getJSON()).toEqual(withTable(results({ align: [null, null] })));
  });

  it('does not happen: a header cell cannot be turned into a data cell', () => {
    const editor = createTestEditor(withTable(results()));
    const header = rowOf(editor, 'th0') + 1;
    editor.view.dispatch(editor.state.tr.setNodeMarkup(header, editor.schema.nodes.tableCell, editor.state.doc.nodeAt(header)?.attrs));
    expect(editor.state.doc.nodeAt(header)?.type.name).toBe('tableHeader');
  });

  it('end the link when the rows no longer match it', () => {
    const editor = createTestEditor(withTable(linked()));
    const row = rowOf(editor, 'tr1c0');
    editor.view.dispatch(editor.state.tr.delete(row, row + (editor.state.doc.nodeAt(row)?.nodeSize ?? 0)));
    expect(tableAttrs(editor).origin).toBeNull();
  });

  it('give a table with fewer alignments than columns one for each', () => {
    const editor = createTestEditor(withTable(results({ align: ['left', 'right'] })));
    select(editor, '6 of 10');
    deleteColumn(editor);
    expect(tableAttrs(editor).align).toEqual(['left']);
    const stored = documentFromJSON(withTable(results({ align: ['left'] })));
    expect(tableAttrsOf(stored).align).toEqual(['left', null]);
  });
});

describe('pasting', () => {
  it('into a cell is the text of a cell: one line, with the marks a cell may carry', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'v2');
    placeCaret(editor, editor.state.selection.to);
    pasteHtml(editor, '<p>one <strong>two</strong></p><p>three</p><ul><li>four</li></ul>');
    expect(cells(editor)[1]?.[0]).toBe('v2one two three four');
    expect(cells(editor)).toHaveLength(3);
    pasteText(editor, ' and\nmore');
    expect(cells(editor)[1]?.[0]).toBe('v2one two three four and more');
    expect(editor.view.dom.querySelectorAll('td strong')).toHaveLength(1);
  });

  it('of text with a very long run of spaces and line ends is read at once', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'v2');
    placeCaret(editor, editor.state.selection.to);
    const started = performance.now();
    pasteHtml(editor, `<span>a${' '.repeat(40_000)}\u00a0b</span>`);
    pasteText(editor, `${' '.repeat(40_000)}c`);
    expect(performance.now() - started).toBeLessThan(500);
    expect(cells(editor)[1]?.[0]).toContain('c');
  });

  it('of a table from elsewhere makes a table, whole, with its first row as the header', () => {
    const editor = createTestEditor(doc(paragraph('a')));
    pasteHtml(editor, '<table><tbody><tr><td>A</td><td>B</td></tr><tr><td>1</td><td><p>2</p><p>x</p></td></tr><tr><td>3</td></tr></tbody></table>');
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['table']);
    expect(cells(editor)).toEqual([['A', 'B'], ['1', '2x'], ['3', '']]);
    expect(editor.state.doc.child(0).child(0).children.map((cell) => cell.type.name)).toEqual(['tableHeader', 'tableHeader']);
    expect(editor.state.doc.child(0).child(1).children.map((cell) => cell.type.name)).toEqual(['tableCell', 'tableCell']);
    expect(tableAttrs(editor).align).toEqual([null, null]);
  });

  it('of a table into a list is text, a paragraph for each row', () => {
    const editor = createTestEditor(doc({ type: 'bulletList', content: [{ type: 'listItem', content: [paragraph('p')] }] }));
    placeCaret(editor, 3);
    pasteHtml(editor, '<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>');
    expect(editor.state.doc.textContent).toBe('A | B1 | 2');
    expect(editor.state.doc.firstChild?.type.name).toBe('bulletList');
    let tables = 0;
    editor.state.doc.descendants((node) => {
      if (node.type.name === 'table') tables += 1;
      return true;
    });
    expect(tables).toBe(0);
  });

  it('of a table with a caption and a column group has the table\'s own first row as its header, not the caption', () => {
    const editor = createTestEditor(doc(paragraph('a')));
    pasteHtml(editor, '<table><caption>Results of the run</caption><colgroup><col><col></colgroup><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>');
    expect(cells(editor)).toEqual([['A', 'B'], ['1', '2']]);
    expect(editor.state.doc.textContent).not.toContain('Results of the run');
  });

  it('of a table with more than twelve columns is text', () => {
    const editor = createTestEditor(doc(paragraph('a')));
    const row = Array.from({ length: 13 }, (_, column) => `<td>${column}</td>`).join('');
    pasteHtml(editor, `<table><tr>${row}</tr></table>`);
    expect(editor.state.doc.children.map((node) => node.type.name)).not.toContain('table');
    expect(editor.state.doc.textContent).toContain('0 | 1 | 2');
  });

  it('of text with no block around it, as a word copied from a web page is, is the text of the cell', () => {
    const editor = createTestEditor(withTable(results()));
    select(editor, 'v2');
    placeCaret(editor, editor.state.selection.to);
    pasteHtml(editor, '<span>word</span>');
    expect(cells(editor)[1]?.[0]).toBe('v2word');
    pasteHtml(editor, 'plain <b>bold</b>');
    expect(cells(editor)[1]?.[0]).toBe('v2wordplain bold');
    expect(editor.view.dom.querySelectorAll('td strong')).toHaveLength(1);
    pasteHtml(editor, '<i>more</i><p>then</p>');
    expect(cells(editor)[1]?.[0]).toBe('v2wordplain boldmore then');
    expect(cells(editor)).toHaveLength(3);
  });

  it('of a table copied here is a table that is no link to the source', () => {
    const editor = createTestEditor(withTable(linked()));
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, rangeOf(editor, 'Suite').from, rangeOf(editor, '10 of 10').to)));
    const whole = copySelection(editor);
    expect(whole).toContain('<table');
    endOfArticle(editor);
    pasteHtml(editor, whole);
    const tables = editor.state.doc.children.filter((node) => node.type.name === 'table');
    expect(tables).toHaveLength(2);
    expect(tables[1]?.attrs.origin).toBeNull();
    expect(tables[0]?.attrs.origin).toEqual(ORIGIN);
  });

  it('of a table of one cell is the text of the cell in a paragraph, with its marks, not a table', () => {
    const editor = createTestEditor(doc(paragraph('a', text('Say:'))));
    placeCaret(editor, editor.state.doc.content.size - 1);
    pasteHtml(editor, '<table><tr><td>one <b>cell</b></td></tr></table>');
    expect(editor.state.doc.children.map((node) => node.textContent)).toEqual(['Say:', 'one cell']);
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph', 'paragraph']);
    expect(editor.view.dom.querySelectorAll('p strong')).toHaveLength(1);
  });

  it('of the text copied inside one cell is that text in a paragraph, not a table that splits it', () => {
    const editor = createTestEditor(withTable(results()));
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, rangeOf(editor, '6 of 10').from + 2, rangeOf(editor, '6 of 10').to)));
    const copied = copySelection(editor);
    expect(copied).not.toContain('<table');
    placeCaret(editor, rangeOf(editor, 'Results').from + 3);
    pasteHtml(editor, copied);
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph', 'table', 'paragraph']);
    expect(editor.state.doc.child(0).textContent).toBe('Resof 10ults.');
  });

  it('of a few cells that are not the whole table is text, a line for each row, since which column the first cell was in is not known', () => {
    const editor = createTestEditor(withTable(results()));
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, rangeOf(editor, '6 of 10').from, rangeOf(editor, 'v3').to)));
    const part = copySelection(editor);
    expect(part).not.toContain('<table');
    endOfArticle(editor);
    pasteHtml(editor, part);
    expect(editor.state.doc.children.filter((node) => node.type.name === 'table')).toHaveLength(1);
    expect(editor.state.doc.children.slice(-2).map((node) => node.textContent)).toEqual(['Done.6 of 10', 'v3']);
  });

  it('of a whole table copied by a selection that starts in a paragraph before it and ends in one after it is a table', () => {
    const editor = createTestEditor(withTable(results()));
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, rangeOf(editor, 'Results').from, rangeOf(editor, 'Done').to)));
    const copied = copySelection(editor);
    expect(copied).toContain('<table');
  });
});

describe('an edit offered for text', () => {
  it('is never placed in a cell, whatever its anchor says', () => {
    const editor = createTestEditor(withTable(results()));
    const { from, to } = rangeOf(editor, '6 of 10');
    const anchor = anchorFromRange(editor.state.doc, from, to);
    expect(anchor).toMatchObject({ blockId: 'tr1c1', quote: '6 of 10' });
    if (!anchor) throw new Error('no anchor');
    expect(replaceAnchor(editor, anchor, '9 of 10')).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(replaceProposal(editor, { target: { kind: 'range', anchor, code: false }, replacement: '9 of 10', commentIds: [] })).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(replaceBlocks(editor, ['tr1c1'], '6 of 10', '9 of 10', { inPlace: true })).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(cells(editor)[1]).toEqual(['v2', '6 of 10']);
  });

  it('is placed in the text around a table as it always was', () => {
    const editor = createTestEditor(withTable(results()));
    const { from, to } = rangeOf(editor, 'Results.');
    const anchor = anchorFromRange(editor.state.doc, from, to);
    if (!anchor) throw new Error('no anchor');
    expect(replaceAnchor(editor, anchor, 'Findings.')).toEqual({ status: 'replaced' });
    expect(editor.state.doc.firstChild?.textContent).toBe('Findings.');
  });
});

describe('updating a table from its source', () => {
  const fresh = { revision: 2, columns: ['Suite', 'Passed'], rows: [{ row: 2, cells: ['v2', '7 of 10'] }, { row: 5, cells: ['v3', '10 of 10'] }] };

  it('plans the cells whose text is not what the source says, whoever wrote them', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN })));
    inCell(editor, 'tr2c0', 2);
    type(editor, ' (edited)');
    const plan = planTableUpdate(editor, 't', fresh);
    expect(plan?.cells.map(({ row, column, value }) => [row, column, value])).toEqual([[0, 1, '7 of 10'], [1, 0, 'v3']]);
  });

  it('finds the values by the row numbers and column names of the link, so a row taken out leaves the others as they are', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN })));
    select(editor, 'v2');
    deleteRow(editor);
    const plan = planTableUpdate(editor, 't', { ...fresh, rows: [{ row: 2, cells: ['v2', '7 of 10'] }, { row: 5, cells: ['v3', '11 of 10'] }] });
    expect(plan?.cells.map(({ row, column, value }) => [row, column, value])).toEqual([[0, 1, '11 of 10']]);
  });

  it('replaces them, notes the revision, and is one undo step', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN })));
    expect(updateTable(editor, 't', fresh)).toBe(true);
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '7 of 10'], ['v3', '10 of 10']]);
    expect(tableAttrs(editor).origin).toEqual({ ...ORIGIN, sourceRevision: 2 });
    editor.commands.undo();
    expect(cells(editor)[1]).toEqual(['v2', '6 of 10']);
    expect(tableAttrs(editor).origin).toEqual(ORIGIN);
  });

  it('leaves a cell alone where the source has no value', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN })));
    updateTable(editor, 't', { ...fresh, rows: [{ row: 2, cells: ['v2', null] }, { row: 5, cells: [null, null] }] });
    expect(cells(editor)).toEqual([['Suite', 'Passed'], ['v2', '6 of 10'], ['v3', '10 of 10']]);
    expect(tableAttrs(editor).origin).toEqual({ ...ORIGIN, sourceRevision: 2 });
  });

  it('empties a cell the source now has nothing in, and keeps the comment that was on a cell it changed', () => {
    const editor = createTestEditor(withTable(results({ origin: ORIGIN })));
    select(editor, '6 of 10');
    addComment(editor, 'm1');
    updateTable(editor, 't', { ...fresh, rows: [{ row: 2, cells: ['v2', '7 of 10'] }, { row: 5, cells: ['', '10 of 10'] }] });
    expect(cells(editor)[2]?.[0]).toBe('');
    expect(extractAnnotations(editor.state.doc)).toEqual([{ id: 'm1', kind: 'comment', blockId: 'tr1c1', start: 0, end: 7, text: '7 of 10' }]);
  });

  it('does nothing for a table that has no link or is not there', () => {
    const editor = createTestEditor(withTable(results()));
    expect(planTableUpdate(editor, 't', fresh)).toBeNull();
    expect(updateTable(editor, 't', fresh)).toBe(false);
    expect(updateTable(editor, 'missing', fresh)).toBe(false);
  });
});
