/** The traces of model calls: what was sent to a model, what came back and what it cost, for a project or for everything a person owns. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type OperationSummary = Schemas['OperationSummaryOut'];
export type OperationDetail = Schemas['OperationDetail'];
export type OperationList = Schemas['OperationList'];
export type OperationStatus = Schemas['OperationStatus'];
export type TraceCall = Schemas['CallOut'];
export type CallOutcome = Schemas['InvocationOutcome'];
export type RetryType = Schemas['RetryType'];
export type CallDetail = Schemas['CallDetail'];

/** Whose traces: those of one project, or every one the signed-in person owns, including work that belongs to no project. */
export type TraceScope = { kind: 'project'; projectId: string } | { kind: 'account' };

export interface TraceQuery {
  /** The `next` of the page before. */
  before?: string;
  /** Keeps the operations that ran for this job. */
  jobId?: string;
  /** Keeps the operations that worked on this article. */
  articleId?: string;
}

const project = (projectId: string) => ({ project_id: projectId });

export async function listTraces(scope: TraceScope, { before, jobId, articleId }: TraceQuery = {}): Promise<OperationList> {
  const query = { before, job_id: jobId, article_id: articleId };
  if (scope.kind === 'account') return unwrap(await api.GET('/settings/traces', { params: { query } }));
  return unwrap(await api.GET('/projects/{project_id}/traces', { params: { path: project(scope.projectId), query } }));
}

export async function getTrace(scope: TraceScope, operationId: string): Promise<OperationDetail> {
  if (scope.kind === 'account') {
    return unwrap(await api.GET('/settings/traces/{operation_id}', { params: { path: { operation_id: operationId } } }));
  }
  return unwrap(
    await api.GET('/projects/{project_id}/traces/{operation_id}', {
      params: { path: { ...project(scope.projectId), operation_id: operationId } },
    }),
  );
}

export async function getTraceCall(scope: TraceScope, operationId: string, callId: string): Promise<CallDetail> {
  if (scope.kind === 'account') {
    return unwrap(
      await api.GET('/settings/traces/{operation_id}/calls/{call_id}', {
        params: { path: { operation_id: operationId, call_id: callId } },
      }),
    );
  }
  return unwrap(
    await api.GET('/projects/{project_id}/traces/{operation_id}/calls/{call_id}', {
      params: { path: { ...project(scope.projectId), operation_id: operationId, call_id: callId } },
    }),
  );
}

/** Removes the traces that have finished. The articles, sources, claims and comments are not touched. */
export async function deleteTraces(scope: TraceScope): Promise<void> {
  if (scope.kind === 'account') {
    unwrap(await api.DELETE('/settings/traces'));
    return;
  }
  unwrap(await api.DELETE('/projects/{project_id}/traces', { params: { path: project(scope.projectId) } }));
}
