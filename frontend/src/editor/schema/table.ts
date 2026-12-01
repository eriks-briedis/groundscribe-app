/**
 * Tables: a header row, then data rows, whose cells hold inline text directly.
 *
 * Written here and not taken from a package, because the document format is
 * smaller than a general table: no merged cells, no widths, nothing but text
 * inside a cell, and a table only at the top level. A schema that cannot say
 * those things is a schema in which they cannot be made.
 *
 * Which rows are the header, that every row is as wide as the first, and the
 * limits on size are not things a content expression can say; the table
 * editing plugin keeps them true (`plugins/tableEditing.ts`).
 */
import { Node as TiptapNode } from '@tiptap/core';
import { DOMParser, Fragment, type Node as ProseMirrorNode, type Schema } from '@tiptap/pm/model';

/** The most columns, and the most data rows below the header, of a table: the server's limits. */
export const MAX_TABLE_COLUMNS = 12;
export const MAX_TABLE_ROWS = 100;

export type Alignment = 'left' | 'center' | 'right';

/** Where a table's values were copied from. `columns` and `rows` have one entry for each column and each data row. */
export interface TableOrigin {
  sourceId: string;
  /** The ordinal of the source revision the values were copied from. */
  sourceRevision: number;
  /** Which table of the source: 0 for a CSV or TSV file. */
  table: number;
  /** The source's names of the columns, in the table's order. */
  columns: string[];
  /** The source's row numbers of the data rows, in the table's order. The header is row 0. */
  rows: number[];
}

/** What a cell may carry: every mark but a claim, which marks a sentence, and a cell holds a value. */
export const CELL_MARKS = 'bold italic code link comment';

const ALIGNMENTS: readonly (Alignment | null)[] = ['left', 'center', 'right', null];

function readAlignments(value: string | null): (Alignment | null)[] | null {
  try {
    const parsed: unknown = JSON.parse(value ?? 'null');
    return Array.isArray(parsed) && parsed.every((entry) => ALIGNMENTS.includes(entry as Alignment | null)) ? (parsed as (Alignment | null)[]) : null;
  } catch {
    return null;
  }
}

/** The text of a pasted or dropped cell, with the marks a cell may carry and no line end. */
function inlineContent(cell: ProseMirrorNode): Fragment {
  const nodes: ProseMirrorNode[] = [];
  cell.descendants((node) => {
    if (node.isText) nodes.push(cell.type.schema.text((node.text ?? '').replace(/\s*[\r\n]+\s*/g, ' '), cell.type.allowedMarks(node.marks)));
    return true;
  });
  return Fragment.fromArray(nodes);
}

/**
 * A cell read from HTML. Its content is parsed as the inside of a cell, so a paragraph or a list in it
 * cannot take the rest of the table with it; what does not fit is flattened into the text.
 */
function readCell(dom: Node, schema: Schema): Fragment {
  const cellType = schema.nodes.tableCell;
  if (!cellType) throw new Error('The schema has no table cell');
  return inlineContent(DOMParser.fromSchema(schema).parse(dom, { topNode: cellType.create() }));
}

function cell(name: 'tableHeader' | 'tableCell', tag: 'th' | 'td') {
  return TiptapNode.create({
    name,
    content: 'text*',
    marks: CELL_MARKS,
    isolating: true,

    parseHTML() {
      return [{ tag, getContent: readCell }];
    },

    renderHTML({ HTMLAttributes }) {
      return [tag, tag === 'th' ? { ...HTMLAttributes, scope: 'col' } : HTMLAttributes, 0];
    },
  });
}

/** A cell of the header row. */
export const TableHeader = cell('tableHeader', 'th');

/** A cell of any other row. */
export const TableCell = cell('tableCell', 'td');

export const TableRow = TiptapNode.create({
  name: 'tableRow',
  content: '(tableHeader | tableCell)+',
  selectable: false,

  parseHTML() {
    return [{ tag: 'tr' }];
  },

  renderHTML() {
    return ['tr', 0];
  },
});

export const Table = TiptapNode.create({
  name: 'table',
  content: 'tableRow+',
  isolating: true,

  addAttributes() {
    return {
      // One entry for each column; `null` leaves a column to the reader's default.
      align: {
        default: null,
        parseHTML: (element) => readAlignments(element.getAttribute('data-align')),
        renderHTML: (attributes) => (attributes.align ? { 'data-align': JSON.stringify(attributes.align) } : {}),
      },
      // The link to a source stays with the table in the document; a copy of the table is a table of its own.
      origin: { default: null, rendered: false },
    };
  },

  // A caption and a column group are not rows: left in, the caption would be read as the header row.
  parseHTML() {
    return [{ tag: 'table' }, { tag: 'caption', ignore: true }, { tag: 'colgroup', ignore: true }];
  },

  // The box scrolls sideways when the table is wider than the page, so the page itself never does.
  renderHTML({ HTMLAttributes }) {
    return ['div', { class: 'table-box' }, ['table', HTMLAttributes, ['tbody', 0]]];
  },
});

/** The top node: a document may hold a table beside its blocks, which no block may. */
export const TableDocument = TiptapNode.create({
  name: 'doc',
  topNode: true,
  content: '(block | table)+',
});
