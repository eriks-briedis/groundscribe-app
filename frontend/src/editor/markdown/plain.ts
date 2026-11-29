/** Markdown read as the plain text the editor's anchors speak of. */
import { blockText } from '../anchors';
import { schema } from '../schema/schema';
import { markdownToDocument } from './parse';

/** The plain text of each text block the Markdown makes, in order: what an anchor's quote would hold. */
export function markdownTextBlocks(markdown: string): string[] {
  const blocks: string[] = [];
  schema.nodeFromJSON(markdownToDocument(markdown)).descendants((node) => {
    if (!node.isTextblock) return true;
    blocks.push(blockText(node));
    return false;
  });
  return blocks;
}

const EDGE_SPACES = /^( *)([\s\S]*?)( *)$/;

/**
 * Markdown for the inside of one paragraph, split at the spaces at its ends. The parser trims those, but in a
 * range they are text: a range can start or end at a space, and what replaces it must too.
 */
export function splitEdgeSpaces(markdown: string): { before: string; core: string; after: string } {
  const [, before = '', core = '', after = ''] = EDGE_SPACES.exec(markdown) ?? [];
  return { before, core, after };
}

/** The plain text that Markdown for the inside of one paragraph makes, spaces at its ends kept. */
export function markdownInlineText(markdown: string): string {
  const { before, core, after } = splitEdgeSpaces(markdown);
  return `${before}${markdownTextBlocks(core).join(' ')}${after}`;
}
