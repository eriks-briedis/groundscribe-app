import { getSchema } from '@tiptap/core';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';

import type { DocumentJSON } from '../types';
import { schemaExtensions } from './extensions';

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

/** Parses and validates stored JSON. Throws if it does not fit the schema. */
export function documentFromJSON(json: DocumentJSON): ProseMirrorNode {
  const node = schema.nodeFromJSON(json);
  node.check();
  return node;
}

export function documentToJSON(node: ProseMirrorNode): DocumentJSON {
  return node.toJSON() as DocumentJSON;
}
