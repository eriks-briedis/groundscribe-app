import { afterEach, describe, expect, it, vi } from 'vitest';

import { commentList } from '@/test/comments';
import { fakeBackend, noConnection, noContent, refusal } from '@/test/backend';

import { decideRevision, getRevisionState, startRevision, stopRevision } from './revision';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

const PATH = '/projects/p-1/articles/a-1/revision';

describe('reading where revising stands', () => {
  it('returns what runs, what waits and how the last one ended', async () => {
    const state = { running_job_id: null, waiting: null, last: { job_id: 'job-r-1', status: 'failed', finished_at: '2026-03-01T10:00:00Z', error: 'The revision stopped: the notes changed while the article was being revised.' } };
    const backend = fakeBackend({ [PATH]: state });

    await expect(getRevisionState(ARTICLE)).resolves.toEqual(state);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: PATH });
  });
});

describe('starting a revision', () => {
  it('names the notes, and the job that was started comes back', async () => {
    const backend = fakeBackend({ [PATH]: () => new Response(JSON.stringify({ job_id: 'job-r-9' }), { status: 202 }) });

    await expect(startRevision(ARTICLE, ['n-1', 'n-2'])).resolves.toEqual({ status: 'started', jobId: 'job-r-9' });
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: PATH, body: { comment_ids: ['n-1', 'n-2'] } });
  });

  it('sends null for every note that waits', async () => {
    const backend = fakeBackend({ [PATH]: () => new Response(JSON.stringify({ job_id: 'job-r-9' }), { status: 202 }) });

    await startRevision(ARTICLE, null);
    expect(backend.commands[0]?.body).toEqual({ comment_ids: null });
  });

  it('says when there is no model connection', async () => {
    fakeBackend({ [PATH]: () => noConnection() });

    await expect(startRevision(ARTICLE, null)).resolves.toMatchObject({ status: 'no_connection', detail: 'Add a model connection in Settings first.' });
  });

  it('says when something is still being written, in the server\'s words', async () => {
    fakeBackend({ [PATH]: () => refusal(409, 'Something is still being written for this article. Wait for it or stop it.') });

    await expect(startRevision(ARTICLE, null)).resolves.toEqual({ status: 'busy', detail: 'Something is still being written for this article. Wait for it or stop it.' });
  });

  it.each(['There are no notes on the whole article.', 'There is nothing to revise yet.'])('says when there is nothing to revise: %s', async (detail) => {
    fakeBackend({ [PATH]: () => refusal(422, detail) });

    await expect(startRevision(ARTICLE, null)).resolves.toEqual({ status: 'nothing', detail });
  });

  it('says how long to wait when revisions come too fast', async () => {
    fakeBackend({ [PATH]: () => refusal(429, 'Too many revisions. Wait a moment.', { 'retry-after': '12' }) });

    await expect(startRevision(ARTICLE, null)).resolves.toEqual({ status: 'wait', retryAfter: 12, detail: 'Too many revisions. Wait a moment.' });
  });

  it('throws what the writer cannot act on', async () => {
    fakeBackend({ [PATH]: () => refusal(404, 'No such project.') });

    await expect(startRevision(ARTICLE, null)).rejects.toMatchObject({ status: 404 });
  });
});

describe('stopping a revision', () => {
  it('sends the delete', async () => {
    const backend = fakeBackend({ [PATH]: () => noContent() });

    await expect(stopRevision(ARTICLE)).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: PATH });
  });
});

describe('deciding about a revision', () => {
  it.each(['accepted', 'discarded'] as const)('tells the server the revision was %s and returns the comments after it', async (decision) => {
    const list = commentList([]);
    const backend = fakeBackend({ [`${PATH}/decision`]: list });

    await expect(decideRevision(ARTICLE, 'job-r-1', decision)).resolves.toEqual(list);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: `${PATH}/decision`, body: { job_id: 'job-r-1', decision } });
  });

  it('carries the sentence of a revision that is no longer waiting', async () => {
    fakeBackend({ [`${PATH}/decision`]: () => refusal(409, 'That revision is no longer waiting.') });

    await expect(decideRevision(ARTICLE, 'job-r-1', 'accepted')).rejects.toMatchObject({ status: 409, detail: 'That revision is no longer waiting.' });
  });
});
