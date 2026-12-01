/** A table as the stored document holds it, built from what a person chose. */
import { newBlockId } from './blockIds';
import type { Alignment, TableOrigin } from './schema/table';
import type { NodeJSON } from './types';

export interface TableDraft {
  /** The text of each header cell. */
  header: readonly string[];
  /** The text of each cell, row by row. */
  rows: readonly (readonly string[])[];
  /** One entry for each column; all `null` when left out. */
  align?: readonly (Alignment | null)[];
  origin?: TableOrigin | null;
}

function cellJSON(type: 'tableHeader' | 'tableCell', text: string): NodeJSON {
  const attrs = { id: newBlockId() };
  return text === '' ? { type, attrs } : { type, attrs, content: [{ type: 'text', text }] };
}

/** The table node, every block with a new id. A cell with no text has no content. */
export function tableJSON({ header, rows, align, origin = null }: TableDraft): NodeJSON {
  return {
    type: 'table',
    attrs: { id: newBlockId(), align: header.map((_, column) => align?.[column] ?? null), origin },
    content: [
      { type: 'tableRow', content: header.map((text) => cellJSON('tableHeader', text)) },
      ...rows.map((row) => ({ type: 'tableRow', content: row.map((text) => cellJSON('tableCell', text)) })),
    ],
  };
}

/** An empty paragraph, which stands after a table put last so that the writer can go on below it. */
export function emptyParagraphJSON(): NodeJSON {
  return { type: 'paragraph', attrs: { id: newBlockId() } };
}

/** The empty table the toolbar offers: three columns and three rows, the header row included. */
export function emptyTableJSON(): NodeJSON {
  const empty = ['', '', ''];
  return tableJSON({ header: empty, rows: [empty, empty] });
}
