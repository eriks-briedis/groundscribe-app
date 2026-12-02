/** Comments on selected text, and the edits the model proposes for them. */
import type { components } from '@contracts/api-types';

import type { ArticleRef } from './articles';
import { api, ApiError, unwrap } from './client';
import { isMissingConnection } from './connections';

type Schemas = components['schemas'];

export type CommentOut = Schemas['CommentOut'];
/**
 * Offsets are UTF-16 code units in the plain text of one block; `quote` is that text.
 * A range with `code` set lies in a code block: its texts are raw text, not Markdown.
 * Blocks with `in_place` set are not neighbours: the replacement has one block for each of them.
 */
export type EditTarget = Schemas['EditTargetRange'] | Schemas['EditTargetBlocks'];
export type ProposalStatus = Schemas['ProposalStatus'];
export type EditProposalOut = Schemas['EditProposalOut'];
export type LastEditRun = Schemas['LastEditRun'];
export type EditRun = Schemas['EditRun'];
/** What `GET /comments` and a decision answer with. */
export type CommentList = Schemas['CommentList'];
export type Decision = Schemas['DecisionKind'];
export type ProposalDecision = Schemas['ProposalDecision'];

export type FixStart =
  | { status: 'started'; jobId: string }
  | { status: 'no_connection'; detail: string }
  /** Edits are already being written for this article. */
  | { status: 'busy'; detail: string }
  | { status: 'wait'; retryAfter: number; detail: string }
  /** There is no comment that can be fixed, or a named one cannot be. */
  | { status: 'nothing'; detail: string };

const at = (article: ArticleRef) => ({ params: { path: { project_id: article.projectId, article_id: article.articleId } } });
const atComment = (article: ArticleRef, commentId: string) => ({ params: { path: { project_id: article.projectId, article_id: article.articleId, comment_id: commentId } } });

export async function listComments(article: ArticleRef): Promise<CommentList> {
  return unwrap(await api.GET('/projects/{project_id}/articles/{article_id}/comments', at(article)));
}

export type CommentScope = CommentOut['scope'];

/** What the writer says about a passage of the article (with the text it was said about), or about the whole of it. */
export type NewComment = { body: string; scope: 'selection'; quote: string } | { body: string; scope: 'article' };

/**
 * Makes the comment (the id is the writer's browser's own) or changes what it says. The scope is always
 * named: a comment on a passage keeps the `quote` it was made with, a note on the whole article has none (the contract wants the field, and an empty one is how a note has no quote),
 * and the server refuses a change of scope.
 */
export async function saveComment(article: ArticleRef, commentId: string, comment: NewComment): Promise<CommentOut> {
  return unwrap(await api.PUT('/projects/{project_id}/articles/{article_id}/comments/{comment_id}', { ...atComment(article, commentId), body: { quote: '', ...comment } }));
}

/** The same comment with other words, in the scope it was made in. */
export function reworded(comment: CommentOut, body: string): NewComment {
  return comment.scope === 'article' ? { body, scope: 'article' } : { body, quote: comment.quote, scope: 'selection' };
}

export async function deleteComment(article: ArticleRef, commentId: string): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}/articles/{article_id}/comments/{comment_id}', atComment(article, commentId)));
}

/**
 * Starts writing edits for the named comments, or for every pending one when
 * none are named. A refusal the writer can act on comes back as a result.
 */
export async function fixComments(article: ArticleRef, commentIds: readonly string[] | null): Promise<FixStart> {
  try {
    const started = unwrap(
      await api.POST('/projects/{project_id}/articles/{article_id}/comments/fix', { ...at(article), body: { comment_ids: commentIds === null ? null : [...commentIds] } }),
    );
    return { status: 'started', jobId: started.job_id };
  } catch (failure) {
    if (!(failure instanceof ApiError)) throw failure;
    if (failure.status === 409) return { status: isMissingConnection(failure) ? 'no_connection' : 'busy', detail: failure.detail };
    if (failure.status === 422) return { status: 'nothing', detail: failure.detail };
    if (failure.status === 429) return { status: 'wait', retryAfter: failure.retryAfter ?? 1, detail: failure.detail };
    throw failure;
  }
}

/** Stops the run that is writing edits, if there is one. What it already proposed stays. */
export async function stopFixing(article: ArticleRef): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}/articles/{article_id}/comments/fix', at(article)));
}

/** Decisions are all or nothing; the answer is the list as it is afterwards. */
export async function decide(article: ArticleRef, decisions: readonly ProposalDecision[]): Promise<CommentList> {
  return unwrap(await api.POST('/projects/{project_id}/articles/{article_id}/proposals/decisions', { ...at(article), body: { decisions: [...decisions] } }));
}
