/**
 * What copying, pasting and dropping do with tables, and with anything dropped into one.
 *
 * A table is put in the article only at its top level, and in the shape the document format accepts: its first row
 * is the header, its rows are made as wide as the widest, and it is not linked to the source of the table it was
 * copied from. Where it cannot go, or cannot be made to fit, it is read as text, one paragraph for each row; a
 * table of one cell is the text of the cell.
 * Dropped into a cell, anything is read as the inline text of the cell, since a cell holds nothing else.
 *
 * Copying part of a table puts text on the clipboard, not a table: the selection holds only the cells that were
 * selected, and which column its first cell was in is not said, so a table made of it would shift them. Only a
 * selection from the start of the first cell to the end of the last is a table.
 */
import { Fragment, Slice, type Node as ProseMirrorNode, type NodeType, type ResolvedPos } from '@tiptap/pm/model';
import type { Selection } from '@tiptap/pm/state';

import { MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, type Alignment } from '../schema/table';
import { cellAt, columnCount } from '../tableModel';

/** The text on one line: each run of line ends, with the spaces around it, becomes one space. Cut by hand: a pattern for it is slow on a long run of spaces. */
function onOneLine(text: string): string {
  const lines = text.split(/[\r\n]+/);
  return lines
    .map((line, index) => {
      const start = index === 0 ? line : line.trimStart();
      return index === lines.length - 1 ? start : start.trimEnd();
    })
    .join(' ');
}

/** The runs of inline content of the fragment: each text block's own, and what stands outside any text block, which is a run of its own. */
function runsOf(content: Fragment): ProseMirrorNode[][] {
  const runs: ProseMirrorNode[][] = [];
  let loose: ProseMirrorNode[] = [];
  const endLoose = () => {
    if (loose.length > 0) runs.push(loose);
    loose = [];
  };
  content.forEach((node) => {
    if (node.isInline) {
      loose.push(node);
      return;
    }
    endLoose();
    if (node.isTextblock) {
      if (node.childCount > 0) runs.push([...node.children]);
    } else {
      runs.push(...runsOf(node.content));
    }
  });
  endLoose();
  return runs;
}

/** The text of the content as a cell holds it: every run of text one after another with a space between. */
function cellText(content: Fragment, cell: NodeType): Fragment {
  const space = () => cell.schema.text(' ');
  return Fragment.fromArray(
    runsOf(content).flatMap((run, index) => [
      ...(index > 0 ? [space()] : []),
      ...run.map((child) => (child.isText ? cell.schema.text(onOneLine(child.text ?? ''), cell.allowedMarks(child.marks)) : space())),
    ]),
  );
}

/** A table that cannot go where it is, as text: a paragraph for each row, or for the one cell of a table of one cell, with its marks. */
function paragraphsOf(table: ProseMirrorNode): ProseMirrorNode[] {
  const { paragraph } = table.type.schema.nodes;
  if (!paragraph) throw new Error('The schema has no paragraph');
  const [row] = table.children;
  if (table.childCount === 1 && row?.childCount === 1) return [paragraph.create(null, row.firstChild?.content)];
  return table.children
    .map((row) => row.children.map((cell) => cell.textContent).join(' | '))
    .filter((line) => line.replace(/[\s|]/g, '') !== '')
    .map((line) => paragraph.create(null, table.type.schema.text(line)));
}

/** The table made to fit the document format, or `null` when no table of the format can be made of it. */
function conformed(table: ProseMirrorNode): ProseMirrorNode | null {
  const { tableRow, tableHeader, tableCell } = table.type.schema.nodes;
  const width = Math.max(...table.children.map((row) => row.childCount));
  const oneCell = table.childCount === 1 && width === 1;
  if (!tableRow || !tableHeader || !tableCell || oneCell || width < 1 || width > MAX_TABLE_COLUMNS || table.childCount - 1 > MAX_TABLE_ROWS) return null;

  const rows = table.children.map((row, index) => {
    const type = index === 0 ? tableHeader : tableCell;
    const cells = row.children.map((cell) => type.create({ id: cell.attrs.id }, cell.content));
    return tableRow.create(null, [...cells, ...Array.from({ length: width - cells.length }, () => type.create())]);
  });
  const said = (table.attrs.align as (Alignment | null)[] | null) ?? [];
  return table.type.create({ ...table.attrs, align: Array.from({ length: width }, (_, column) => said[column] ?? null), origin: null }, rows);
}

/** The slice with each table replaced by the nodes `rewrite` makes of it, or kept as it is where it answers `null`. */
function rewriteTables(slice: Slice, rewrite: (table: ProseMirrorNode, index: number) => ProseMirrorNode[] | null): Slice {
  const nodes: ProseMirrorNode[] = [];
  const last = slice.content.childCount - 1;
  let [openStart, openEnd] = [slice.openStart, slice.openEnd];
  slice.content.forEach((node, _offset, index) => {
    const replaced = node.type.name === 'table' ? rewrite(node, index) : null;
    if (!replaced) {
      nodes.push(node);
      return;
    }
    nodes.push(...replaced);
    // A table that fits is a block of its own, not open at either end, whatever the clipboard said; lines of text stay open as it was.
    const closed = replaced[0]?.type.name === 'table';
    if (index === 0) openStart = closed ? 0 : Math.min(openStart, 1);
    if (index === last) openEnd = closed ? 0 : Math.min(openEnd, 1);
  });
  return nodes.length === 0 ? Slice.empty : new Slice(Fragment.fromArray(nodes), openStart, openEnd);
}

/** The slice made to fit where it is dropped: `$from` is the start of what it replaces. */
export function fitSlice(slice: Slice, $from: ResolvedPos): Slice {
  if ($from.parent.type.name === 'tableCell' || $from.parent.type.name === 'tableHeader') {
    return new Slice(cellText(slice.content, $from.parent.type), 0, 0);
  }
  // At the top level of the document a table can stand; in a list or a quotation it cannot.
  const wholeTables = $from.depth <= 1;
  return rewriteTables(slice, (table) => {
    const fitted = wholeTables ? conformed(table) : null;
    return fitted ? [fitted] : paragraphsOf(table);
  });
}

function startsTable($pos: ResolvedPos): boolean {
  const at = cellAt($pos);
  return at?.row === 0 && at.column === 0 && $pos.parentOffset === 0;
}

function endsTable($pos: ResolvedPos): boolean {
  const at = cellAt($pos);
  return at !== null && at.row === at.table.childCount - 1 && at.column === columnCount(at.table) - 1 && $pos.parentOffset === $pos.parent.content.size;
}

/** What copying the selection puts on the clipboard: a table that the selection begins or ends inside is its text, unless the selection takes it from its first cell to its last. */
export function copiedSlice(slice: Slice, selection: Selection): Slice {
  const last = slice.content.childCount - 1;
  return rewriteTables(slice, (table, index) => {
    const partAtStart = index === 0 && slice.openStart > 0 && !startsTable(selection.$from);
    const partAtEnd = index === last && slice.openEnd > 0 && !endsTable(selection.$to);
    return partAtStart || partAtEnd ? paragraphsOf(table) : null;
  });
}
