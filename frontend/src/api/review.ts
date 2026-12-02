/** The editorial review: the model reads the saved article as an editor would, and the writer decides what to do with its notes. */
import type { components } from '@contracts/api-types';

import type { ArticleRef } from './articles';
import { api, ApiError, unwrap } from './client';
import { isMissingConnection } from './connections';

type Schemas = components['schemas'];

/** The line for the editor, the review that runs, and the latest review that finished. */
export type ReviewState = Schemas['ReviewState'];
export type Review = Schemas['ReviewOut'];
export type ReviewNote = Schemas['ReviewNoteOut'];
export type ReviewVerdict = Schemas['ReviewVerdict'];
export type ReviewNoteKind = Schemas['ReviewNoteKind'];
export type NoteDecision = Schemas['NoteDecision'];
export type NoteWeight = Schemas['NoteWeight'];

/** The longest line the server keeps for the editor. */
export const BRIEF_LIMIT = 500;

export type ReviewStart =
  | { status: 'started'; jobId: string }
  | { status: 'no_connection'; detail: string }
  /** Something else is being written for the article, or a review is already under way. */
  | { status: 'busy'; detail: string }
  | { status: 'wait'; retryAfter: number; detail: string }
  /** The article has no text, or the line for the editor is too long. */
  | { status: 'refused'; detail: string };

const at = (article: ArticleRef) => ({ params: { path: { project_id: article.projectId, article_id: article.articleId } } });
const atNote = (article: ArticleRef, noteId: string) => ({ params: { path: { project_id: article.projectId, article_id: article.articleId, note_id: noteId } } });

export async function getReview(article: ArticleRef): Promise<ReviewState> {
  return unwrap(await api.GET('/projects/{project_id}/articles/{article_id}/review', at(article)));
}

/**
 * Starts a review of the saved article. A line for the editor is kept for the next review, an empty one clears it, and
 * `null` uses the one that was kept. The editor is told what it found in the rounds before and what the writer did
 * about it, unless the writer starts over (`fresh`), which makes the new review round 1 once it is made. A refusal the
 * writer can act on comes back as a result.
 */
export async function startReview(article: ArticleRef, brief: string | null, fresh = false): Promise<ReviewStart> {
  try {
    const started = unwrap(await api.POST('/projects/{project_id}/articles/{article_id}/review', { ...at(article), body: { brief, fresh } }));
    return { status: 'started', jobId: started.job_id };
  } catch (failure) {
    if (!(failure instanceof ApiError)) throw failure;
    if (failure.status === 409) return { status: isMissingConnection(failure) ? 'no_connection' : 'busy', detail: failure.detail };
    if (failure.status === 422) return { status: 'refused', detail: failure.detail };
    if (failure.status === 429) return { status: 'wait', retryAfter: failure.retryAfter ?? 1, detail: failure.detail };
    throw failure;
  }
}

/** Stops the review that is running. The review the article already has stays. */
export async function stopReview(article: ArticleRef): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}/articles/{article_id}/review', at(article)));
}

/**
 * Tells the server what the writer did with a note. An accepted note names the comment it became, which must be made
 * first; a reopened one forgets it. The answer is the note as it is afterwards.
 */
export async function decideNote(article: ArticleRef, noteId: string, decision: NoteDecision, commentId: string | null = null): Promise<ReviewNote> {
  return unwrap(await api.POST('/projects/{project_id}/articles/{article_id}/review/notes/{note_id}/decision', { ...atNote(article, noteId), body: { decision, comment_id: commentId } }));
}
