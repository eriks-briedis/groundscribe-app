import type { DocumentJSON, NodeJSON } from '@/editor';

/**
 * The ids of the comments marked in the document, in the order they are read.
 *
 * Read straight off the stored shape rather than through the schema: it runs
 * on every change to the article, and a document the editor holds is already valid.
 */
export function commentsInDocumentOrder(document: DocumentJSON): string[] {
  const found = new Set<string>();
  const visit = (node: NodeJSON) => {
    for (const mark of node.marks ?? []) {
      const id = mark.attrs?.commentId;
      if (mark.type === 'comment' && typeof id === 'string') found.add(id);
    }
    node.content?.forEach(visit);
  };
  visit(document);
  return [...found];
}
