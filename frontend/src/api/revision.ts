/** Revising the whole article: the notes on it answered by one rewrite, which the writer takes entirely or not at all. */
import type { components } from '@contracts/api-types';

import type { ArticleRef } from './articles';
import { api, ApiError, unwrap } from './client';
import type { CommentList } from './comments';
import { isMissingConnection } from './connections';

type Schemas = components['schemas'];

/** Where revising stands: one that runs, one that waits for the writer, and how the last one ended. */
export type RevisionState = Schemas['ArticleRevisionState'];
/** A finished revision that the writer has not decided on. */
export type WaitingRevision = Schemas['ArticleRevisionOut'];
export type LastRevision = Schemas['LastRevisionRun'];
export type RevisionDecision = Schemas['RevisionDecision'];

export type RevisionStart =
  | { status: 'started'; jobId: string }
  | { status: 'no_connection'; detail: string }
  /** Something else is being written for the article, or there is nothing to revise. */
  | { status: 'busy'; detail: string }
  | { status: 'wait'; retryAfter: number; detail: string }
  /** No note can be revised: there are none that wait, a named one cannot be, or the article has no text. */
  | { status: 'nothing'; detail: string };

const at = (article: ArticleRef) => ({ params: { path: { project_id: article.projectId, article_id: article.articleId } } });

export async function getRevisionState(article: ArticleRef): Promise<RevisionState> {
  return unwrap(await api.GET('/projects/{project_id}/articles/{article_id}/revision', at(article)));
}

/**
 * Starts a revision that answers the named notes, or every note that waits when none are named. A refusal the
 * writer can act on comes back as a result.
 */
export async function startRevision(article: ArticleRef, commentIds: readonly string[] | null): Promise<RevisionStart> {
  try {
    const started = unwrap(await api.POST('/projects/{project_id}/articles/{article_id}/revision', { ...at(article), body: { comment_ids: commentIds === null ? null : [...commentIds] } }));
    return { status: 'started', jobId: started.job_id };
  } catch (failure) {
    if (!(failure instanceof ApiError)) throw failure;
    if (failure.status === 409) return { status: isMissingConnection(failure) ? 'no_connection' : 'busy', detail: failure.detail };
    if (failure.status === 422) return { status: 'nothing', detail: failure.detail };
    if (failure.status === 429) return { status: 'wait', retryAfter: failure.retryAfter ?? 1, detail: failure.detail };
    throw failure;
  }
}

/** Stops the revision that is running. One that is finished and waiting is left alone. */
export async function stopRevision(article: ArticleRef): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}/articles/{article_id}/revision', at(article)));
}

/**
 * Tells the server what the writer did with the revision that waits. The answer is the comments as they are
 * after it: the notes are applied when it was used, and pending again when it was not.
 */
export async function decideRevision(article: ArticleRef, jobId: string, decision: RevisionDecision): Promise<CommentList> {
  return unwrap(await api.POST('/projects/{project_id}/articles/{article_id}/revision/decision', { ...at(article), body: { job_id: jobId, decision } }));
}
