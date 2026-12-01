/**
 * The document schema: which nodes and marks exist and what they carry.
 *
 * Everything that reads or writes documents (the editor, the Markdown
 * conversion, the tests) is bound to this one list.
 */
import { Extension, type Extensions } from '@tiptap/core';
import { Code } from '@tiptap/extension-code';
import { CodeBlock } from '@tiptap/extension-code-block';
import { Heading } from '@tiptap/extension-heading';
import { OrderedList } from '@tiptap/extension-list';
import { StarterKit } from '@tiptap/starter-kit';

import { Claim, Comment } from './annotations';
import { Link } from './link';
import { Table, TableCell, TableDocument, TableHeader, TableRow } from './table';

/** The nodes that hold text. Each carries a stable `id`; anchors point at them. A table cell is one. */
export const TEXT_BLOCK_TYPES = ['paragraph', 'heading', 'codeBlock', 'tableHeader', 'tableCell'] as const;

/** The nodes with an `id`: the text blocks, and a table, which holds none but is named by its id. */
export const IDENTIFIED_TYPES = [...TEXT_BLOCK_TYPES, 'table'] as const;

const BLOCK_ID_DOM_ATTRIBUTE = 'data-block-id';

const BlockIdAttribute = Extension.create({
  name: 'blockIdAttribute',

  addGlobalAttributes() {
    return [
      {
        types: [...IDENTIFIED_TYPES],
        attributes: {
          id: {
            default: null,
            parseHTML: (element) => element.getAttribute(BLOCK_ID_DOM_ATTRIBUTE),
            renderHTML: (attributes) => (attributes.id ? { [BLOCK_ID_DOM_ATTRIBUTE]: attributes.id as string } : {}),
          },
        },
      },
    ];
  },
});

export const schemaExtensions: Extensions = [
  StarterKit.configure({
    // Replaced by one that also holds a table.
    document: false,
    heading: false,
    code: false,
    codeBlock: false,
    orderedList: false,
    link: false,
    strike: false,
    underline: false,
    // Keeps the document exactly what the author made; nothing is appended behind their back.
    trailingNode: false,
  }),
  // A heading is one line: Markdown cannot express a line break inside one.
  Heading.extend({ content: 'text*' }).configure({ levels: [1, 2, 3] }),
  // Inline code combines with every other mark, so annotations and links survive it.
  Code.extend({ excludes: '' }),
  // Code keeps annotations but no formatting.
  CodeBlock.extend({ marks: 'claim comment' }),
  OrderedList.extend({
    addAttributes() {
      return {
        start: {
          default: 1,
          parseHTML: (element) => Number.parseInt(element.getAttribute('start') ?? '', 10) || 1,
        },
      };
    },
  }),
  Link,
  Claim,
  Comment,
  TableDocument,
  Table,
  TableRow,
  TableHeader,
  TableCell,
  BlockIdAttribute,
];
