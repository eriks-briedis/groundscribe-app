import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent, refusal } from '@/test/backend';
import { callDetail, operation, operationWithCalls } from '@/test/traces';

import { deleteTraces, getTrace, getTraceCall, listTraces } from './traces';

afterEach(() => vi.unstubAllGlobals());

const PROJECT = { kind: 'project', projectId: 'p-1' } as const;
const ACCOUNT = { kind: 'account' } as const;

describe('listing traces', () => {
  it("asks for a project's page, newest first as the server gives it", async () => {
    const page = { operations: [operation()], next: 'cursor-2' };
    const backend = fakeBackend({ '/projects/p-1/traces': page });

    await expect(listTraces(PROJECT)).resolves.toEqual(page);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/traces' });
    expect(backend.requests[0]?.query.toString()).toBe('');
  });

  it('hands the cursor and the job back as the server names them', async () => {
    const backend = fakeBackend({ '/projects/p-1/traces': { operations: [], next: null } });

    await listTraces(PROJECT, { before: 'cursor-2', jobId: 'job-9' });

    expect(backend.requests[0]?.query.get('before')).toBe('cursor-2');
    expect(backend.requests[0]?.query.get('job_id')).toBe('job-9');
  });

  it('keeps the list to one article when asked, in either scope', async () => {
    const backend = fakeBackend({
      '/projects/p-1/traces': { operations: [], next: null },
      '/settings/traces': { operations: [], next: null },
    });

    await listTraces(PROJECT, { articleId: 'a-1' });
    await listTraces(ACCOUNT, { articleId: 'a-1' });

    expect(backend.requests.map((request) => request.query.get('article_id'))).toEqual(['a-1', 'a-1']);
  });

  it("asks for everything the person owns under Settings", async () => {
    const backend = fakeBackend({ '/settings/traces': { operations: [], next: null } });

    await listTraces(ACCOUNT);

    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/settings/traces' });
  });

  it("throws the server's sentence for a cursor it did not give", async () => {
    fakeBackend({ '/projects/p-1/traces': () => refusal(422, 'That is not a place in the list.') });

    await expect(listTraces(PROJECT, { before: 'nonsense' })).rejects.toMatchObject({ status: 422, detail: 'That is not a place in the list.' });
  });
});

describe('reading one operation and one call', () => {
  it('reads an operation with its calls, in either scope', async () => {
    const detail = operationWithCalls([]);
    const backend = fakeBackend({ '/projects/p-1/traces/op-1': detail, '/settings/traces/op-1': detail });

    await expect(getTrace(PROJECT, 'op-1')).resolves.toEqual(detail);
    await expect(getTrace(ACCOUNT, 'op-1')).resolves.toEqual(detail);
    expect(backend.requests.map(({ path }) => path)).toEqual(['/projects/p-1/traces/op-1', '/settings/traces/op-1']);
  });

  it('reads a call with what it sent and what came back, in either scope', async () => {
    const detail = callDetail();
    const backend = fakeBackend({ '/projects/p-1/traces/op-1/calls/call-1': detail, '/settings/traces/op-1/calls/call-1': detail });

    await expect(getTraceCall(PROJECT, 'op-1', 'call-1')).resolves.toEqual(detail);
    await expect(getTraceCall(ACCOUNT, 'op-1', 'call-1')).resolves.toEqual(detail);
    expect(backend.requests.map(({ path }) => path)).toEqual(['/projects/p-1/traces/op-1/calls/call-1', '/settings/traces/op-1/calls/call-1']);
  });

  it('throws that there is no such operation', async () => {
    fakeBackend({ '/projects/p-1/traces/op-9': () => refusal(404, 'No such operation.') });

    await expect(getTrace(PROJECT, 'op-9')).rejects.toMatchObject({ status: 404, detail: 'No such operation.' });
  });
});

describe('deleting traces', () => {
  it("deletes a project's, and all of the person's under Settings", async () => {
    const backend = fakeBackend({ '/projects/p-1/traces': () => noContent(), '/settings/traces': () => noContent() });

    await expect(deleteTraces(PROJECT)).resolves.toBeUndefined();
    await expect(deleteTraces(ACCOUNT)).resolves.toBeUndefined();
    expect(backend.commands.map(({ method, path }) => `${method} ${path}`)).toEqual(['DELETE /projects/p-1/traces', 'DELETE /settings/traces']);
  });
});
