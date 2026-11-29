import type { StoredDocument } from '@/api/projects';

interface Node {
  text?: string;
  content?: Node[];
}

function hasText(node: Node): boolean {
  if (node.text !== undefined && node.text.trim() !== '') return true;
  return (node.content ?? []).some(hasText);
}

/** Whether the article holds no words: a draft brought in may then become the article without asking. */
export function isEmptyArticle(document: StoredDocument): boolean {
  return !hasText(document as unknown as Node);
}
