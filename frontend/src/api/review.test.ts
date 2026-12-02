import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noConnection, noContent, refusal } from '@/test/backend';
import { reviewNote, reviewState } from '@/test/review';

import { decideNote, getReview, startReview, stopReview } from './review';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

const PATH = '/projects/p-1/articles/a-1/review';

describe('reading the review', () => {
  it('returns the line for the editor, what runs and the latest review', async () => {
    const state = reviewState({ brief: 'For engineers.' });
    const backend = fakeBackend({ [PATH]: state });

    await expect(getReview(ARTICLE)).resolves.toEqual(state);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: PATH });
  });
});

describe('starting a review', () => {
  it('sends the line, and the job that was started comes back', async () => {
    const backend = fakeBackend({ [PATH]: () => new Response(JSON.stringify({ job_id: 'job-v-9' }), { status: 202 }) });

    await expect(startReview(ARTICLE, 'For engineers.')).resolves.toEqual({ status: 'started', jobId: 'job-v-9' });
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: PATH, body: { brief: 'For engineers.' } });
  });

  it('sends an empty line to clear it, and null to use the one that was kept', async () => {
    const backend = fakeBackend({ [PATH]: () => new Response(JSON.stringify({ job_id: 'job-v-9' }), { status: 202 }) });

    await startReview(ARTICLE, '');
    await startReview(ARTICLE, null);

    expect(backend.commands.map(({ body }) => body)).toEqual([
      { brief: '', fresh: false },
      { brief: null, fresh: false },
    ]);
  });

  it('sends that the writer starts over, so that the editor is not told of the earlier rounds', async () => {
    const backend = fakeBackend({ [PATH]: () => new Response(JSON.stringify({ job_id: 'job-v-9' }), { status: 202 }) });

    await startReview(ARTICLE, null, true);

    expect(backend.commands[0]?.body).toEqual({ brief: null, fresh: true });
  });

  it('says when there is no model connection', async () => {
    fakeBackend({ [PATH]: () => noConnection() });

    await expect(startReview(ARTICLE, null)).resolves.toEqual({ status: 'no_connection', detail: 'Add a model connection in Settings first.' });
  });

  it('says when something is being written, in the server\'s words', async () => {
    fakeBackend({ [PATH]: () => refusal(409, 'A review is already under way.') });

    await expect(startReview(ARTICLE, null)).resolves.toEqual({ status: 'busy', detail: 'A review is already under way.' });
  });

  it('says when there is nothing to review, or the line is too long', async () => {
    fakeBackend({ [PATH]: () => refusal(422, 'There is nothing to review yet.') });

    await expect(startReview(ARTICLE, null)).resolves.toEqual({ status: 'refused', detail: 'There is nothing to review yet.' });
  });

  it('says how long to wait when reviews come too fast', async () => {
    fakeBackend({ [PATH]: () => refusal(429, 'Too many reviews. Wait a moment.', { 'retry-after': '20' }) });

    await expect(startReview(ARTICLE, null)).resolves.toEqual({ status: 'wait', retryAfter: 20, detail: 'Too many reviews. Wait a moment.' });
  });

  it('throws what the writer cannot act on', async () => {
    fakeBackend({ [PATH]: () => refusal(404, 'No such project.') });

    await expect(startReview(ARTICLE, null)).rejects.toMatchObject({ status: 404 });
  });
});

describe('stopping a review', () => {
  it('sends the delete', async () => {
    const backend = fakeBackend({ [PATH]: () => noContent() });

    await expect(stopReview(ARTICLE)).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: PATH });
  });
});

describe('deciding about a note', () => {
  it('names the comment an accepted note became', async () => {
    const accepted = reviewNote({ status: 'accepted', comment_id: 'c-1' });
    const backend = fakeBackend({ [`${PATH}/notes/v-1/decision`]: accepted });

    await expect(decideNote(ARTICLE, 'v-1', 'accepted', 'c-1')).resolves.toEqual(accepted);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: `${PATH}/notes/v-1/decision`, body: { decision: 'accepted', comment_id: 'c-1' } });
  });

  it('names no comment for a note that was discarded or reopened', async () => {
    const backend = fakeBackend({ [`${PATH}/notes/v-1/decision`]: reviewNote() });

    await decideNote(ARTICLE, 'v-1', 'discarded');
    await decideNote(ARTICLE, 'v-1', 'reopened');

    expect(backend.commands.map(({ body }) => body)).toEqual([
      { decision: 'discarded', comment_id: null },
      { decision: 'reopened', comment_id: null },
    ]);
  });

  it('carries the sentence of a note that was decided already', async () => {
    fakeBackend({ [`${PATH}/notes/v-1/decision`]: () => refusal(409, 'This note has been decided already.') });

    await expect(decideNote(ARTICLE, 'v-1', 'discarded')).rejects.toMatchObject({ status: 409, detail: 'This note has been decided already.' });
  });
});
