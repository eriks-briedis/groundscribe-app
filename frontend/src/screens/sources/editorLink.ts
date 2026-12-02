import type { ArticleSummary } from '@/api/articles';
import { buildPath } from '@/app/router';

export interface EditorLink {
  to: string;
  label: string;
}

/**
 * Where the Sources page leads on from: the editor of the project's only article, or of the one the writer came from
 * when there are several; the project's page when it has no article, when it has several and none is known, or
 * until its articles are known.
 */
export function editorLink(projectId: string, articles: readonly ArticleSummary[] | null, cameFrom: string | null): EditorLink {
  const project = { to: buildPath('/projects/:projectId', { projectId }), label: 'Open the project' };
  const [only] = articles ?? [];
  const article = articles?.length === 1 ? only : articles?.find(({ id }) => id === cameFrom);
  if (article === undefined) return project;
  return { to: buildPath('/projects/:projectId/articles/:articleId/editor', { projectId, articleId: article.id }), label: 'Open editor' };
}
