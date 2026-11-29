/** Drafts: an article written by the writer's model from a short brief and the sources chosen for it. */
import type { components } from '@contracts/api-types';

import { api, ApiError, unwrap } from './client';
import { isMissingConnection } from './connections';

type Schemas = components['schemas'];

/** How long the draft should be; the words are what the writer reads on the brief screen. */
export type DraftLength = Schemas['DraftLength'];
/** What the writer asked for. A field left empty is `null`; `source_ids` of `null` means every source that was read. */
export type DraftBrief = Required<Schemas['DraftRequest']>;
/** The newest draft that has ended, successfully or not. */
export type FinishedDraft = Omit<Schemas['LastDraft'], 'brief'> & { brief: DraftBrief };
export type DraftState = Omit<Schemas['DraftState'], 'last'> & { last: FinishedDraft | null };

export type DraftStart =
  | { status: 'started'; jobId: string }
  | { status: 'no_connection'; detail: string }
  | { status: 'wait'; retryAfter: number; detail: string };

const at = (projectId: string) => ({ params: { path: { project_id: projectId } } });

/** Whether a draft is being written, and how the last one ended. */
export async function getDraft(projectId: string): Promise<DraftState> {
  return unwrap(await api.GET('/projects/{project_id}/draft', at(projectId))) as DraftState;
}

/**
 * Starts a draft. If one is already being written the answer is that one's job.
 * A refusal the writer can act on comes back as a result: there is no model
 * connection (409), or drafts are coming too fast (429). A brief the server
 * will not accept (422) is thrown as an `ApiError` naming the field.
 */
export async function startDraft(projectId: string, brief: DraftBrief): Promise<DraftStart> {
  try {
    const started = unwrap(await api.POST('/projects/{project_id}/draft', { ...at(projectId), body: brief }));
    return { status: 'started', jobId: started.job_id };
  } catch (failure) {
    if (isMissingConnection(failure)) return { status: 'no_connection', detail: failure.detail };
    if (failure instanceof ApiError && failure.status === 429) {
      return { status: 'wait', retryAfter: failure.retryAfter ?? 1, detail: failure.detail };
    }
    throw failure;
  }
}

/** Stops the draft being written, if there is one. Nothing is inserted from it. */
export async function cancelDraft(projectId: string): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}/draft', at(projectId)));
}
