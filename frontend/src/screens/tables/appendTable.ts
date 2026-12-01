import { ApiError } from '@/api/client';
import { openDocument, saveDocument, type StoredDocument } from '@/api/projects';
import { buildPath, navigate } from '@/app/router';
import { emptyParagraphJSON, type NodeJSON } from '@/editor';

const isEmptyParagraph = (node: NodeJSON) => node.type === 'paragraph' && (node.content ?? []).length === 0;

/**
 * Puts a table at the end of the saved article, where the writer who chose it is not in the editor, and opens
 * the editor at it. The article's last block stays last if it is an empty paragraph, which is what a new article
 * has; else one is added after the table, to write in. A save that finds the article changed meanwhile is refused,
 * and nothing is overwritten.
 */
export async function appendTableToArticle(projectId: string, table: NodeJSON): Promise<void> {
  const article = await openDocument(projectId);
  const blocks = (article.document as unknown as { content?: NodeJSON[] }).content ?? [];
  const last = blocks.at(-1);
  const content = last && isEmptyParagraph(last) ? [...blocks.slice(0, -1), table, last] : [...blocks, table, emptyParagraphJSON()];
  const outcome = await saveDocument(projectId, { document: { ...article.document, content } as StoredDocument, baseEtag: article.etag });
  if (outcome.status === 'conflict') throw new ApiError(409, outcome.detail);
  navigate(`${buildPath('/projects/:projectId/editor', { projectId })}?table=${encodeURIComponent(String(table.attrs?.id))}`);
}
