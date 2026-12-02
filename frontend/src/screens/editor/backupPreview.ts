import type { StoredDocument } from '@/api/articles';

interface Node {
  type?: string;
  text?: string;
  content?: Node[];
}

const TEXT_BLOCKS = new Set(['paragraph', 'heading', 'codeBlock', 'tableHeader', 'tableCell']);

function plainText(node: Node): string {
  return node.text ?? (node.content ?? []).map(plainText).join('');
}

function blockTexts(node: Node): string[] {
  if (node.type !== undefined && TEXT_BLOCKS.has(node.type)) return [plainText(node)];
  return (node.content ?? []).flatMap(blockTexts);
}

/** How many characters of a copy are shown to tell it from the others. */
const PREVIEW_LENGTH = 80;

/** What tells one unsaved version from another: how its text begins, and how long it is. */
export function previewOf(document: StoredDocument): { start: string; words: number } {
  const text = blockTexts(document).join(' ').replace(/\s+/g, ' ').trim();
  const start = text.length > PREVIEW_LENGTH ? `${text.slice(0, PREVIEW_LENGTH).trimEnd()}…` : text;
  return { start, words: text === '' ? 0 : text.split(' ').length };
}
