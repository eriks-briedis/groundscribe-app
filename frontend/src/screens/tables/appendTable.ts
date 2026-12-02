import { createArticle, openDocument, saveDocument, type ArticleRef, type StoredDocument } from '@/api/articles';
import { ApiError } from '@/api/client';
import { buildPath, navigate } from '@/app/router';
import { emptyParagraphJSON, type NodeJSON } from '@/editor';

const isEmptyParagraph = (node: NodeJSON) => node.type === 'paragraph' && (node.content ?? []).length === 0;

/** Opens the editor of the article at the table that was put in it. */
function openAtTable({ projectId, articleId }: ArticleRef, table: NodeJSON): void {
  navigate(`${buildPath('/projects/:projectId/articles/:articleId/editor', { projectId, articleId })}?table=${encodeURIComponent(String(table.attrs?.id))}`);
}

/**
 * Puts a table at the end of the saved article, where the writer who chose it is not in the editor, and opens
 * the editor at it. The article's last block stays last if it is an empty paragraph, which is what a new article
 * has; else one is added after the table, to write in. A save that finds the article changed meanwhile is refused,
 * and nothing is overwritten.
 */
export async function appendTableToArticle(article: ArticleRef, table: NodeJSON): Promise<void> {
  const opened = await openDocument(article);
  const blocks = (opened.document as unknown as { content?: NodeJSON[] }).content ?? [];
  const last = blocks.at(-1);
  const content = last && isEmptyParagraph(last) ? [...blocks.slice(0, -1), table, last] : [...blocks, table, emptyParagraphJSON()];
  const outcome = await saveDocument(article, { document: { ...opened.document, content } as StoredDocument, baseEtag: opened.etag });
  if (outcome.status === 'conflict') throw new ApiError(409, outcome.detail);
  openAtTable(article, table);
}

/** Makes a new article of the project that holds the table, with an empty paragraph after it to write in, and opens the editor at it. */
export async function startArticleWithTable(projectId: string, table: NodeJSON): Promise<void> {
  const made = await createArticle(projectId, { document: { type: 'doc', content: [table, emptyParagraphJSON()] } });
  openAtTable({ projectId, articleId: made.id }, table);
}
