/** Markdown read as the plain text the editor's anchors speak of. */
import { blockText } from '../anchors';
import { schema } from '../schema/schema';
import { markdownToDocument } from './parse';

/** The plain text of each text block the Markdown of a model makes, in order: what an anchor's quote would hold. A pipe table in it is text. */
export function markdownTextBlocks(markdown: string): string[] {
  const blocks: string[] = [];
  schema.nodeFromJSON(markdownToDocument(markdown, { readTables: false })).descendants((node) => {
    if (!node.isTextblock) return true;
    blocks.push(blockText(node));
    return false;
  });
  return blocks;
}

/**
 * Markdown for the inside of one paragraph, split at the spaces at its ends. The parser trims those, but in a
 * range they are text: a range can start or end at a space, and what replaces it must too.
 */
export function splitEdgeSpaces(markdown: string): { before: string; core: string; after: string } {
  let start = 0;
  while (markdown[start] === ' ') start += 1;
  let end = markdown.length;
  while (end > start && markdown[end - 1] === ' ') end -= 1;
  return { before: markdown.slice(0, start), core: markdown.slice(start, end), after: markdown.slice(end) };
}

/** The plain text that Markdown for the inside of one paragraph makes, spaces at its ends kept. */
export function markdownInlineText(markdown: string): string {
  const { before, core, after } = splitEdgeSpaces(markdown);
  return `${before}${markdownTextBlocks(core).join(' ')}${after}`;
}
