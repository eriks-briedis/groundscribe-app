/** Where the model calls are shown: the same three pages under a project and under Settings. */
import type { ArticleRef } from '@/api/articles';
import type { TraceScope } from '@/api/traces';

import { buildPath } from './router';

/** `path`, kept to the article of the list it was reached from, which the pages under the list carry on. */
function keptTo(path: string, articleId: string | null): string {
  return articleId === null ? path : `${path}?${new URLSearchParams({ article: articleId })}`;
}

/** The scope's list; a project's is kept to `articleId` when it is given. */
export function listPlace(scope: TraceScope, articleId: string | null = null): string {
  return scope.kind === 'project'
    ? keptTo(buildPath('/projects/:projectId/model-calls', { projectId: scope.projectId }), articleId)
    : '/settings/model-calls';
}

export function operationPlace(scope: TraceScope, operationId: string, articleId: string | null = null): string {
  return scope.kind === 'project'
    ? keptTo(buildPath('/projects/:projectId/model-calls/:operationId', { projectId: scope.projectId, operationId }), articleId)
    : buildPath('/settings/model-calls/:operationId', { operationId });
}

export function callPlace(scope: TraceScope, operationId: string, callId: string, articleId: string | null = null): string {
  return scope.kind === 'project'
    ? keptTo(buildPath('/projects/:projectId/model-calls/:operationId/calls/:callId', { projectId: scope.projectId, operationId, callId }), articleId)
    : buildPath('/settings/model-calls/:operationId/calls/:callId', { operationId, callId });
}

/** What a project's list is kept to: the operations of one job, of one article, or both. */
export interface TraceFilter {
  jobId: string | null;
  articleId: string | null;
}

/** The project's list, kept to what `filter` names. */
export function filteredPlace(projectId: string, { jobId, articleId }: TraceFilter): string {
  const query = new URLSearchParams();
  if (jobId !== null) query.set('job', jobId);
  if (articleId !== null) query.set('article', articleId);
  const kept = query.toString();
  return `${listPlace({ kind: 'project', projectId })}${kept === '' ? '' : `?${kept}`}`;
}

/** The project's list, kept to the operations of one job of the article. */
export function jobPlace(article: ArticleRef, jobId: string): string {
  return filteredPlace(article.projectId, { jobId, articleId: article.articleId });
}

/** The project's list, kept to the operations that worked on the article. */
export function articlePlace(article: ArticleRef): string {
  return filteredPlace(article.projectId, { jobId: null, articleId: article.articleId });
}

function inSearch(search: string, name: string): string | null {
  const value = new URLSearchParams(search).get(name);
  return value === null || value === '' ? null : value;
}

/** The job a list is kept to, named by `?job=`; `null` for the whole list. */
export function jobInSearch(search: string): string | null {
  return inSearch(search, 'job');
}

/** The article a list is kept to, named by `?article=`; `null` for every article. */
export function articleInSearch(search: string): string | null {
  return inSearch(search, 'article');
}

/** What tells one scope from another, for what is loaded for it. */
export function scopeKey(scope: TraceScope): string {
  return scope.kind === 'project' ? scope.projectId : 'account';
}
