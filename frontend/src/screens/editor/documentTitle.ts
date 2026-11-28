import type { StoredDocument } from '@/api/projects';

interface Node {
  type?: string;
  text?: string;
  attrs?: { level?: number };
  content?: Node[];
}

function plainText(node: Node): string {
  return node.text ?? (node.content ?? []).map(plainText).join('');
}

function firstHeadingText(node: Node): string | null {
  if (node.type === 'heading' && node.attrs?.level === 1) {
    const text = plainText(node).replace(/\s+/g, ' ').trim();
    if (text !== '') return text;
  }
  for (const child of node.content ?? []) {
    const found = firstHeadingText(child);
    if (found !== null) return found;
  }
  return null;
}

/**
 * The title the server gives a project that nobody has renamed: the article's
 * first heading. The header follows it between loads, so it says what the
 * server will say. With no heading the title is left as it was.
 */
export function titleFromDocument(document: StoredDocument, current: string): string {
  return firstHeadingText(document) ?? current;
}
