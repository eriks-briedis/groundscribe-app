/**
 * Stable ids on text blocks, table cells among them, and on tables.
 *
 * An anchor names a block by id, so an id must survive edits and must never
 * be shared by two blocks. Splitting a paragraph or pasting a copied one
 * produces a second node with the same id; the one that holds the start of
 * the original text keeps it and the other gets a fresh one.
 */
import { Extension } from '@tiptap/core';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';
import { Plugin, PluginKey, type Transaction } from '@tiptap/pm/state';
import { Transform } from '@tiptap/pm/transform';

import { IDENTIFIED_TYPES } from './schema/extensions';

const ID_LENGTH = 10;
const ID_ALPHABET = 'abcdefghijklmnopqrstuvwxyz0123456789';

/** A new id: ten random characters, as the document format says. */
export function newBlockId(): string {
  const random = crypto.getRandomValues(new Uint8Array(ID_LENGTH));
  return Array.from(random, (byte) => ID_ALPHABET[byte % ID_ALPHABET.length]).join('');
}

function carriesId(node: ProseMirrorNode): boolean {
  return (IDENTIFIED_TYPES as readonly string[]).includes(node.type.name);
}

interface IdentifiedBlock {
  pos: number;
  node: ProseMirrorNode;
}

function identifiedBlocks(doc: ProseMirrorNode): IdentifiedBlock[] {
  const blocks: IdentifiedBlock[] = [];
  doc.descendants((node, pos) => {
    if (!carriesId(node)) return true;
    blocks.push({ pos, node });
    // A table holds the blocks that are its cells.
    return !node.isTextblock;
  });
  return blocks;
}

/**
 * The positions whose id must be replaced: blocks without one, and every
 * holder of a duplicated id except `keeper(id)` (by default the first).
 */
function blocksNeedingIds(doc: ProseMirrorNode, keeper: (id: string) => number | undefined): number[] {
  const holders = new Map<string, number[]>();
  const needing: number[] = [];
  for (const { pos, node } of identifiedBlocks(doc)) {
    const id = node.attrs.id as string | null;
    if (!id) needing.push(pos);
    else holders.set(id, [...(holders.get(id) ?? []), pos]);
  }
  for (const [id, positions] of holders) {
    if (positions.length < 2) continue;
    const preferred = keeper(id);
    const kept = preferred !== undefined && positions.includes(preferred) ? preferred : positions[0];
    needing.push(...positions.filter((pos) => pos !== kept));
  }
  return needing;
}

/** Gives every text block of a document a unique id, keeping the ids it already has. */
export function ensureBlockIds(doc: ProseMirrorNode): ProseMirrorNode {
  const transform = new Transform(doc);
  for (const pos of blocksNeedingIds(doc, () => undefined)) {
    transform.setNodeAttribute(pos, 'id', newBlockId());
  }
  return transform.doc;
}

const blockIdKey = new PluginKey('blockIds');

/**
 * Where the block that held `id` before the transactions sits after them:
 * the block its first character is in now. Enter at the start of a paragraph
 * leaves an empty paragraph where the block was and moves the text down, and
 * the id goes with the text, because annotations and anchors mean the text.
 */
function positionAfter(id: string, before: ProseMirrorNode, transactions: readonly Transaction[], after: ProseMirrorNode): number | undefined {
  const original = identifiedBlocks(before).find(({ node }) => node.attrs.id === id);
  if (!original) return undefined;
  const firstCharacter = transactions.reduce((pos, transaction) => transaction.mapping.map(pos), original.pos + 1);
  const $firstCharacter = after.resolve(firstCharacter);
  return carriesId($firstCharacter.parent) ? $firstCharacter.before() : undefined;
}

export const BlockIds = Extension.create({
  name: 'blockIds',

  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: blockIdKey,
        appendTransaction(transactions, oldState, newState) {
          if (!transactions.some((transaction) => transaction.docChanged)) return null;
          // The block that had the id before keeps it; the copy is renamed.
          const needing = blocksNeedingIds(newState.doc, (id) => positionAfter(id, oldState.doc, transactions, newState.doc));
          if (needing.length === 0) return null;
          const transaction = newState.tr;
          for (const pos of needing) transaction.setNodeAttribute(pos, 'id', newBlockId());
          return transaction;
        },
      }),
    ];
  },
});
