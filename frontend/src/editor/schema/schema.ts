import { getSchema } from '@tiptap/core';
import type { Node as ProseMirrorNode, Schema } from '@tiptap/pm/model';
import { Transform } from '@tiptap/pm/transform';

import { alignmentsOf, tablesOf } from '../tableModel';
import type { DocumentJSON } from '../types';
import { schemaExtensions } from './extensions';
import { isAllowedHref } from './link';

/** The schema, for code that works on documents without an editor instance. */
export const schema = getSchema(schemaExtensions);

const NODE_NAMES = [
  'doc',
  'paragraph',
  'heading',
  'codeBlock',
  'blockquote',
  'bulletList',
  'orderedList',
  'listItem',
  'horizontalRule',
  'table',
  'tableRow',
  'tableHeader',
  'tableCell',
  'hardBreak',
] as const;
const MARK_NAMES = ['bold', 'italic', 'code', 'link', 'claim', 'comment'] as const;

function named<Name extends string, Type>(names: readonly Name[], types: Record<string, Type>): Record<Name, Type> {
  return Object.fromEntries(
    names.map((name) => {
      const type = types[name];
      if (!type) throw new Error(`The schema has no "${name}"`);
      return [name, type];
    }),
  ) as Record<Name, Type>;
}

export const nodes = named(NODE_NAMES, schema.nodes);
export const marks = named(MARK_NAMES, schema.marks);

/** The document without the links that may not be followed; their text stays. */
function withoutUnsafeLinks(doc: ProseMirrorNode): ProseMirrorNode {
  const transform = new Transform(doc);
  doc.descendants((node, pos) => {
    for (const mark of node.marks) {
      if (mark.type.name === 'link' && !isAllowedHref(mark.attrs.href)) transform.removeMark(pos, pos + node.nodeSize, mark);
    }
  });
  return transform.doc;
}

/** The document with each table's alignments given for every column: a table may be stored without them. */
function withTableAlignments(doc: ProseMirrorNode): ProseMirrorNode {
  const transform = new Transform(doc);
  for (const { table, pos } of tablesOf(doc)) transform.setNodeAttribute(pos, 'align', alignmentsOf(table));
  return transform.doc;
}

/**
 * Parses and validates stored JSON. Throws if it does not fit the schema.
 * `into` is the schema of a live editor when the node is meant for one.
 */
export function documentFromJSON(json: DocumentJSON, into: Schema = schema): ProseMirrorNode {
  const node = into.nodeFromJSON(json);
  node.check();
  return withTableAlignments(withoutUnsafeLinks(node));
}

export function documentToJSON(node: ProseMirrorNode): DocumentJSON {
  return node.toJSON() as DocumentJSON;
}
