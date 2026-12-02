import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noConnection, noContent, refusal } from '@/test/backend';
import { brief, draftState, finishedDraft } from '@/test/draft';

import { cancelDraft, getDraft, startDraft } from './draft';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

const PATH = '/projects/p-1/articles/a-1/draft';

describe('reading the state of the draft', () => {
  it('returns what is running and how the last draft ended', async () => {
    const state = draftState({ running_job_id: 'job-2', last: finishedDraft() });
    const backend = fakeBackend({ [PATH]: state });

    await expect(getDraft(ARTICLE)).resolves.toEqual(state);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: PATH });
  });

  it('says so when the project is not this person\'s', async () => {
    fakeBackend({ [PATH]: () => refusal(404, 'No such article.') });

    await expect(getDraft(ARTICLE)).rejects.toMatchObject({ status: 404, detail: 'No such article.' });
  });
});

describe('starting a draft', () => {
  it('sends the brief and returns the job to follow on 202', async () => {
    const backend = fakeBackend({ [PATH]: () => new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202 }) });
    const sent = brief({ notes: 'I trusted the number.', source_ids: ['s-1'] });

    await expect(startDraft(ARTICLE, sent)).resolves.toEqual({ status: 'started', jobId: 'job-1' });
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: PATH, body: sent });
  });

  it('throws the refusal of a brief, naming the field', async () => {
    fakeBackend({ [PATH]: () => new Response(JSON.stringify({ detail: 'Say what the article should say.', field: 'pointers' }), { status: 422 }) });

    await expect(startDraft(ARTICLE, brief({ pointers: null }))).rejects.toMatchObject({
      status: 422,
      detail: 'Say what the article should say.',
      field: 'pointers',
    });
  });

  it('answers with a result when there is no model connection', async () => {
    fakeBackend({ [PATH]: () => noConnection('Add a model connection first.') });

    await expect(startDraft(ARTICLE, brief())).resolves.toEqual({ status: 'no_connection', detail: 'Add a model connection first.' });
  });

  it('does not take any other refusal for a missing connection', async () => {
    fakeBackend({ [PATH]: () => refusal(409, 'Add a model connection first.') });

    await expect(startDraft(ARTICLE, brief())).rejects.toMatchObject({ status: 409 });
  });

  it('answers with how long to wait when drafts come too fast', async () => {
    fakeBackend({ [PATH]: () => refusal(429, 'Too many drafts.', { 'Retry-After': '12' }) });

    await expect(startDraft(ARTICLE, brief())).resolves.toEqual({ status: 'wait', retryAfter: 12, detail: 'Too many drafts.' });
  });

  it('throws any other failure', async () => {
    fakeBackend({ [PATH]: () => refusal(500, 'Broken.') });

    await expect(startDraft(ARTICLE, brief())).rejects.toMatchObject({ status: 500 });
  });
});

describe('stopping a draft', () => {
  it('asks the server to cancel, and has nothing to say back', async () => {
    const backend = fakeBackend({ [PATH]: () => noContent() });

    await expect(cancelDraft(ARTICLE)).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: PATH });
  });
});
