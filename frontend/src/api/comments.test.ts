import { afterEach, describe, expect, it, vi } from 'vitest';

import { comment, commentList, proposal } from '@/test/comments';
import { fakeBackend, noConnection, noContent, refusal } from '@/test/backend';

import { decide, deleteComment, fixComments, listComments, reworded, saveComment, stopFixing } from './comments';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

const BASE = '/projects/p-1/articles/a-1/comments';

describe('listing comments', () => {
  it('returns the comments, the proposals and where the run stands', async () => {
    const list = commentList([comment()], [proposal()], { running_job_id: 'job-1' });
    const backend = fakeBackend({ [BASE]: list });

    await expect(listComments(ARTICLE)).resolves.toEqual(list);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: BASE });
  });
});

describe('saving a comment', () => {
  it('puts the writer\'s own id, the instruction and the selected text', async () => {
    const saved = comment({ id: 'a1b2' });
    const backend = fakeBackend({ [`${BASE}/a1b2`]: () => new Response(JSON.stringify(saved), { status: 201 }) });

    await expect(saveComment(ARTICLE, 'a1b2', { body: 'Cut it.', quote: 'Some text', scope: 'selection' })).resolves.toEqual(saved);
    expect(backend.commands[0]).toMatchObject({ method: 'PUT', path: `${BASE}/a1b2`, body: { body: 'Cut it.', quote: 'Some text', scope: 'selection' } });
  });

  it('carries the sentence of a refusal', async () => {
    fakeBackend({ [`${BASE}/a1b2`]: () => refusal(409, 'A project can have 200 comments.') });

    await expect(saveComment(ARTICLE, 'a1b2', { body: 'Cut it.', quote: 'x', scope: 'selection' })).rejects.toMatchObject({
      status: 409,
      detail: 'A project can have 200 comments.',
    });
  });
});

describe('deleting a comment', () => {
  it('sends the delete', async () => {
    const backend = fakeBackend({ [`${BASE}/m-1`]: () => noContent() });

    await expect(deleteComment(ARTICLE, 'm-1')).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: `${BASE}/m-1` });
  });
});

describe('fixing comments', () => {
  const FIX = `${BASE}/fix`;

  it('names the comments, and the job that was started comes back', async () => {
    const backend = fakeBackend({ [FIX]: () => new Response(JSON.stringify({ job_id: 'job-9' }), { status: 202 }) });

    await expect(fixComments(ARTICLE, ['m-1', 'm-2'])).resolves.toEqual({ status: 'started', jobId: 'job-9' });
    expect(backend.commands[0]).toMatchObject({ method: 'POST', body: { comment_ids: ['m-1', 'm-2'] } });
  });

  it('sends null for every pending comment', async () => {
    const backend = fakeBackend({ [FIX]: () => new Response(JSON.stringify({ job_id: 'job-9' }), { status: 202 }) });

    await fixComments(ARTICLE, null);

    expect(backend.commands[0]?.body).toEqual({ comment_ids: null });
  });

  it('answers that there is no model connection', async () => {
    fakeBackend({ [FIX]: () => noConnection('Add a model connection in Settings first.') });

    await expect(fixComments(ARTICLE, null)).resolves.toEqual({ status: 'no_connection', detail: 'Add a model connection in Settings first.' });
  });

  it('tells a missing connection by the field the server names, not by its words', async () => {
    fakeBackend({ [FIX]: () => noConnection('Nothing to ask the model with.') });

    await expect(fixComments(ARTICLE, null)).resolves.toEqual({ status: 'no_connection', detail: 'Nothing to ask the model with.' });
  });

  it('answers that edits are still being written, even when the words mention a model connection', async () => {
    fakeBackend({ [FIX]: () => refusal(409, 'Your model connection is already writing edits for this project.') });

    await expect(fixComments(ARTICLE, null)).resolves.toMatchObject({ status: 'busy' });
  });

  it('answers that edits are still being written', async () => {
    fakeBackend({ [FIX]: () => refusal(409, 'Edits are still being written. Wait for them or stop them.') });

    await expect(fixComments(ARTICLE, null)).resolves.toEqual({
      status: 'busy',
      detail: 'Edits are still being written. Wait for them or stop them.',
    });
  });

  it('answers that there is nothing to fix', async () => {
    fakeBackend({ [FIX]: () => refusal(422, 'There are no pending comments.') });

    await expect(fixComments(ARTICLE, null)).resolves.toEqual({ status: 'nothing', detail: 'There are no pending comments.' });
  });

  it('answers how long to wait when fixes come too fast', async () => {
    fakeBackend({ [FIX]: () => refusal(429, 'Too many requests.', { 'Retry-After': '12' }) });

    await expect(fixComments(ARTICLE, null)).resolves.toEqual({ status: 'wait', retryAfter: 12, detail: 'Too many requests.' });
  });

  it('throws what it cannot name', async () => {
    fakeBackend({ [FIX]: () => refusal(404, 'No such project.') });

    await expect(fixComments(ARTICLE, null)).rejects.toMatchObject({ status: 404 });
  });

  it('stops the run', async () => {
    const backend = fakeBackend({ [FIX]: () => noContent() });

    await stopFixing(ARTICLE);

    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: FIX });
  });
});

describe('deciding on proposals', () => {
  const DECISIONS = '/projects/p-1/articles/a-1/proposals/decisions';

  it('sends the decisions together and returns the list as it is afterwards', async () => {
    const after = commentList([comment({ status: 'applied' })]);
    const backend = fakeBackend({ [DECISIONS]: after });
    const decisions = [
      { proposal_id: 'x-1', decision: 'accepted' as const },
      { proposal_id: 'x-2', decision: 'stale' as const },
    ];

    await expect(decide(ARTICLE, decisions)).resolves.toEqual(after);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', body: { decisions } });
  });

  it('carries the sentence of a refused decision', async () => {
    fakeBackend({ [DECISIONS]: () => refusal(409, 'That edit was already decided.') });

    await expect(decide(ARTICLE, [{ proposal_id: 'x-1', decision: 'accepted' }])).rejects.toMatchObject({
      status: 409,
      detail: 'That edit was already decided.',
    });
  });
});

describe('rewording a comment', () => {
  it('keeps a comment on a passage on its passage', () => {
    expect(reworded(comment({ quote: 'Some text' }), 'Cut it.')).toEqual({ body: 'Cut it.', quote: 'Some text', scope: 'selection' });
  });

  it('keeps a note on the whole article a note, which the server would refuse to change', () => {
    expect(reworded(comment({ scope: 'article', quote: '' }), 'Lead with the failure.')).toEqual({ body: 'Lead with the failure.', scope: 'article' });
  });

  it('sends a note with no quote and with the scope named', async () => {
    const backend = fakeBackend({ [`${BASE}/n-1`]: () => new Response(JSON.stringify(comment({ id: 'n-1', scope: 'article', quote: '' })), { status: 201 }) });

    await saveComment(ARTICLE, 'n-1', { body: 'Lead with the failure.', scope: 'article' });
    expect(backend.commands[0]?.body).toEqual({ body: 'Lead with the failure.', quote: '', scope: 'article' });
  });
});
