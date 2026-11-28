import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, fakeEventSource, refusal } from '@/test/backend';

import { getJob, subscribeToJob } from './jobs';

afterEach(() => vi.unstubAllGlobals());

describe('background jobs', () => {
  it('reads one job by id', async () => {
    const job = { id: 'job 1', kind: 'claim_check', status: 'running' };
    const backend = fakeBackend({ '/jobs/job%201': job });

    await expect(getJob('job 1')).resolves.toEqual(job);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/jobs/job%201' });
  });

  it('says so when the job is not this person\'s to see', async () => {
    fakeBackend({ '/jobs/other': () => refusal(404, 'No such job.') });

    await expect(getJob('other')).rejects.toMatchObject({ status: 404, detail: 'No such job.' });
  });

  it('offers the progress stream of a job beside its state', () => {
    const stream = fakeEventSource();
    const heard: string[] = [];

    const stop = subscribeToJob('job-1', (event) => heard.push(event.event));
    stream.emit({ event: 'job.progress', data: { done: 1, total: 4 } });
    stop();

    expect(stream.url()).toMatch(/\/api\/jobs\/job-1\/events$/);
    expect(heard).toEqual(['job.progress']);
    expect(stream.closed()).toBe(true);
  });
});
