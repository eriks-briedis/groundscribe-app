/** Where the model calls are shown: the same three pages under a project and under Settings. */
import type { TraceScope } from '@/api/traces';
import { buildPath } from '@/app/router';

export function listPlace(scope: TraceScope): string {
  return scope.kind === 'project' ? buildPath('/projects/:projectId/model-calls', { projectId: scope.projectId }) : '/settings/model-calls';
}

export function operationPlace(scope: TraceScope, operationId: string): string {
  return scope.kind === 'project'
    ? buildPath('/projects/:projectId/model-calls/:operationId', { projectId: scope.projectId, operationId })
    : buildPath('/settings/model-calls/:operationId', { operationId });
}

export function callPlace(scope: TraceScope, operationId: string, callId: string): string {
  return scope.kind === 'project'
    ? buildPath('/projects/:projectId/model-calls/:operationId/calls/:callId', { projectId: scope.projectId, operationId, callId })
    : buildPath('/settings/model-calls/:operationId/calls/:callId', { operationId, callId });
}

/** The project's list, kept to the operations of one job. */
export function jobPlace(projectId: string, jobId: string): string {
  return `${listPlace({ kind: 'project', projectId })}?${new URLSearchParams({ job: jobId })}`;
}

/** The job a list is kept to, named by `?job=`; `null` for the whole list. */
export function jobInSearch(search: string): string | null {
  const job = new URLSearchParams(search).get('job');
  return job === null || job === '' ? null : job;
}

/** What tells one scope from another, for what is loaded for it. */
export function scopeKey(scope: TraceScope): string {
  return scope.kind === 'project' ? scope.projectId : 'account';
}
