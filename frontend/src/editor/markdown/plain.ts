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
