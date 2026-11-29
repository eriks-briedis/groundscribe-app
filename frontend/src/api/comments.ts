/** Comments on selected text, and the edits the model proposes for them. */
import type { components } from '@contracts/api-types';

import { ApiError, request } from './client';

type Schemas = components['schemas'];

export type CommentOut = Schemas['CommentOut'];
/** Offsets are UTF-16 code units in the plain text of one block; `quote` is that text. */
export type EditTarget = Schemas['EditTargetRange'] | Schemas['EditTargetBlocks'];
export type ProposalStatus = Schemas['ProposalStatus'];
export type EditProposalOut = Schemas['EditProposalOut'];
export type LastEditRun = Schemas['LastEditRun'];
export type EditRun = Schemas['EditRun'];
/** What `GET /comments` and a decision answer with. */
export type CommentList = Schemas['CommentList'];
export type Decision = Schemas['DecisionKind'];
export type ProposalDecision = Schemas['ProposalDecision'];

/** The body each route answers with is the generated type the caller names. */
function call<Body>(method: 'GET' | 'PUT' | 'POST' | 'DELETE', path: string, body?: unknown): Promise<Body> {
  return request<Body>(method, path, body);
}

export type FixStart =
  | { status: 'started'; jobId: string }
  | { status: 'no_connection'; detail: string }
  /** Edits are already being written for this project. */
  | { status: 'busy'; detail: string }
  | { status: 'wait'; retryAfter: number; detail: string }
  /** There is no comment that can be fixed, or a named one cannot be. */
  | { status: 'nothing'; detail: string };

const root = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/comments`;

export function listComments(projectId: string): Promise<CommentList> {
  return call('GET', root(projectId));
}

/** Makes the comment (the id is the writer's browser's own) or changes what it says; `quote` is kept from the first time. */
export function saveComment(projectId: string, commentId: string, comment: { body: string; quote: string }): Promise<CommentOut> {
  return call('PUT', `${root(projectId)}/${encodeURIComponent(commentId)}`, comment);
}

export async function deleteComment(projectId: string, commentId: string): Promise<void> {
  await call('DELETE', `${root(projectId)}/${encodeURIComponent(commentId)}`);
}

/** The server words the refusal for no connection; this is how it is told apart from "already running". */
const NO_CONNECTION = /model connection/i;

/**
 * Starts writing edits for the named comments, or for every pending one when
 * none are named. A refusal the writer can act on comes back as a result.
 */
export async function fixComments(projectId: string, commentIds: readonly string[] | null): Promise<FixStart> {
  try {
    const started = await call<{ job_id: string }>('POST', `${root(projectId)}/fix`, { comment_ids: commentIds === null ? null : [...commentIds] });
    return { status: 'started', jobId: started.job_id };
  } catch (failure) {
    if (!(failure instanceof ApiError)) throw failure;
    if (failure.status === 409) {
      return { status: NO_CONNECTION.test(failure.detail) ? 'no_connection' : 'busy', detail: failure.detail };
    }
    if (failure.status === 422) return { status: 'nothing', detail: failure.detail };
    if (failure.status === 429) return { status: 'wait', retryAfter: failure.retryAfter ?? 1, detail: failure.detail };
    throw failure;
  }
}

/** Stops the run that is writing edits, if there is one. What it already proposed stays. */
export async function stopFixing(projectId: string): Promise<void> {
  await call('DELETE', `${root(projectId)}/fix`);
}

/** Decisions are all or nothing; the answer is the list as it is afterwards. */
export function decide(projectId: string, decisions: readonly ProposalDecision[]): Promise<CommentList> {
  return call('POST', `/projects/${encodeURIComponent(projectId)}/proposals/decisions`, { decisions });
}
