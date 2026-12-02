import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noConnection, noContent, refusal } from '@/test/backend';
import { claim, claimList, detail, evidence } from '@/test/claims';

import {
  attachEvidence,
  checkClaims,
  discardClaim,
  getClaim,
  listClaims,
  removeEvidence,
  reopenClaim,
  resolveClaim,
  suggestEvidence,
} from './claims';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

const BASE = '/projects/p-1/articles/a-1/claims';

describe('listing claims', () => {
  it('returns the counts and the claims as the server sent them', async () => {
    const list = claimList([claim({ state: 'contradicted' })]);
    const backend = fakeBackend({ [BASE]: { counts: list.counts, claims: list.claims } });

    const listed = await listClaims(ARTICLE);

    expect(listed.counts.contradicted).toBe(1);
    expect(listed.claims).toEqual(list.claims);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: BASE });
  });

  it('passes on the proposed claims and the check state when the server sends them', async () => {
    const proposed = claim({ id: 'c-2', attached: false });
    const check = { running_job_id: 'job-1', last: null };
    fakeBackend({ [BASE]: { ...claimList([]), pending: [proposed], check } });

    await expect(listClaims(ARTICLE)).resolves.toMatchObject({ pending: [proposed], check });
  });
});

describe('reading one claim', () => {
  it('returns the claim with its history', async () => {
    const one = detail(claim());
    const backend = fakeBackend({ [`${BASE}/c-1`]: one });

    await expect(getClaim(ARTICLE, 'c-1')).resolves.toEqual(one);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: `${BASE}/c-1` });
  });

  it('says so when the claim is not this project\'s', async () => {
    fakeBackend({ [`${BASE}/other`]: () => refusal(404, 'No such claim.') });

    await expect(getClaim(ARTICLE, 'other')).rejects.toMatchObject({ status: 404, detail: 'No such claim.' });
  });
});

describe('evidence', () => {
  const link = { source_id: 's-1', revision_ordinal: 1, segment_ordinal: 0 };

  it('links a passage and returns the claim', async () => {
    const linked = claim({ evidence: [evidence({ attached_by: 'author', stance: 'cited' })] });
    const backend = fakeBackend({ [`${BASE}/c-1/evidence`]: () => new Response(JSON.stringify(linked), { status: 201 }) });

    await expect(attachEvidence(ARTICLE, 'c-1', link)).resolves.toEqual(linked);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', body: link });
  });

  it('accepts the answer for a passage that was already linked', async () => {
    fakeBackend({ [`${BASE}/c-1/evidence`]: claim() });

    await expect(attachEvidence(ARTICLE, 'c-1', link)).resolves.toMatchObject({ id: 'c-1' });
  });

  it('sends a whole-file link with its note', async () => {
    const backend = fakeBackend({ [`${BASE}/c-1/evidence`]: claim() });

    await attachEvidence(ARTICLE, 'c-1', { ...link, segment_ordinal: null, note: 'A photo of the whiteboard' });

    expect(backend.commands[0]?.body).toEqual({ ...link, segment_ordinal: null, note: 'A photo of the whiteboard' });
  });

  it('carries the field a refusal is about', async () => {
    fakeBackend({ [`${BASE}/c-1/evidence`]: () => new Response(JSON.stringify({ detail: 'Say what it shows.', field: 'note' }), { status: 422 }) });

    await expect(attachEvidence(ARTICLE, 'c-1', { ...link, segment_ordinal: null })).rejects.toMatchObject({
      status: 422,
      field: 'note',
      detail: 'Say what it shows.',
    });
  });

  it('is refused with 409 when the limit of links is reached', async () => {
    fakeBackend({ [`${BASE}/c-1/evidence`]: () => refusal(409, 'A claim can have 10 links.') });

    await expect(attachEvidence(ARTICLE, 'c-1', link)).rejects.toMatchObject({ status: 409 });
  });

  it('removes a link and returns the claim', async () => {
    const backend = fakeBackend({ [`${BASE}/c-1/evidence/e-1`]: claim() });

    await expect(removeEvidence(ARTICLE, 'c-1', 'e-1')).resolves.toMatchObject({ id: 'c-1' });
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: `${BASE}/c-1/evidence/e-1` });
  });
});

describe('resolving', () => {
  it('keeps the sentence with a reason and a note', async () => {
    const backend = fakeBackend({ [`${BASE}/c-1/resolve`]: claim({ state: 'resolved' }) });

    await expect(resolveClaim(ARTICLE, 'c-1', { reason: 'source_wrong', note: 'The run config shows it.' })).resolves.toMatchObject({
      state: 'resolved',
    });
    expect(backend.commands[0]?.body).toEqual({ reason: 'source_wrong', note: 'The run config shows it.' });
  });

  it('carries the 422 that asks for a note', async () => {
    fakeBackend({ [`${BASE}/c-1/resolve`]: () => new Response(JSON.stringify({ detail: 'Say why.', field: 'note' }), { status: 422 }) });

    await expect(resolveClaim(ARTICLE, 'c-1', { reason: 'other' })).rejects.toMatchObject({ field: 'note' });
  });

  it('is refused with 409 when the state does not allow it', async () => {
    fakeBackend({ [`${BASE}/c-1/resolve`]: () => refusal(409, 'Already resolved.') });

    await expect(resolveClaim(ARTICLE, 'c-1', { reason: 'interpretation' })).rejects.toMatchObject({ status: 409 });
  });

  it('opens a resolved claim again', async () => {
    const backend = fakeBackend({ [`${BASE}/c-1/reopen`]: claim({ state: 'needs_rechecking' }) });

    await expect(reopenClaim(ARTICLE, 'c-1')).resolves.toMatchObject({ state: 'needs_rechecking' });
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: `${BASE}/c-1/reopen` });
  });

  it('is refused with 409 when the claim is not resolved', async () => {
    fakeBackend({ [`${BASE}/c-1/reopen`]: () => refusal(409, 'Not resolved.') });

    await expect(reopenClaim(ARTICLE, 'c-1')).rejects.toMatchObject({ status: 409 });
  });
});

describe('suggesting evidence', () => {
  const answer = { hits: [], unreadable: [{ source: { id: 's-9', name: 'whiteboard-photo.png' }, revision_ordinal: 1 }] };

  it('searches for the claim\'s own words when there is no query', async () => {
    const backend = fakeBackend({ [`${BASE}/c-1/candidates`]: answer });

    await expect(suggestEvidence(ARTICLE, 'c-1')).resolves.toEqual(answer);
    expect(backend.requests[0]?.query.has('q')).toBe(false);
  });

  it('searches for what was typed', async () => {
    const backend = fakeBackend({ [`${BASE}/c-1/candidates`]: answer });

    await suggestEvidence(ARTICLE, 'c-1', 'latency');

    expect(backend.requests[0]?.query.get('q')).toBe('latency');
  });
});

describe('checking', () => {
  const route = `${BASE}/check`;

  it('starts a check of everything and returns the job to follow', async () => {
    const backend = fakeBackend({ [route]: () => new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202 }) });

    await expect(checkClaims(ARTICLE, 'all')).resolves.toEqual({ status: 'started', jobId: 'job-1' });
    expect(backend.commands[0]?.body).toEqual({ scope: 'all', claim_ids: null });
  });

  it('names the claims when asked for exactly those', async () => {
    const backend = fakeBackend({ [route]: () => new Response(JSON.stringify({ job_id: 'job-2' }), { status: 202 }) });

    await checkClaims(ARTICLE, 'claims', ['c-1']);

    expect(backend.commands[0]?.body).toEqual({ scope: 'claims', claim_ids: ['c-1'] });
  });

  it('reports that there is no model connection instead of failing', async () => {
    fakeBackend({ [route]: () => noConnection() });

    await expect(checkClaims(ARTICLE, 'open')).resolves.toEqual({
      status: 'no_connection',
      detail: 'Add a model connection in Settings first.',
    });
  });

  it('does not take any other refusal for a missing connection', async () => {
    fakeBackend({ [route]: () => refusal(409, 'A check is already running on your model connection.') });

    await expect(checkClaims(ARTICLE, 'open')).rejects.toMatchObject({ status: 409 });
  });

  it('reports how long to wait when checks come too fast', async () => {
    fakeBackend({ [route]: () => refusal(429, 'Too many checks.', { 'Retry-After': '30' }) });

    await expect(checkClaims(ARTICLE, 'all')).resolves.toEqual({ status: 'wait', retryAfter: 30, detail: 'Too many checks.' });
  });

  it('fails for a server that does not have the route', async () => {
    fakeBackend({});

    await expect(checkClaims(ARTICLE, 'all')).rejects.toMatchObject({ status: 404 });
  });
});

describe('discarding a proposed claim', () => {
  it('removes it', async () => {
    const backend = fakeBackend({ [`${BASE}/c-2`]: () => noContent() });

    await expect(discardClaim(ARTICLE, 'c-2')).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: `${BASE}/c-2` });
  });

  it('is refused with 409 for a claim that is in the article', async () => {
    fakeBackend({ [`${BASE}/c-1`]: () => refusal(409, 'Only a proposed claim can be discarded.') });

    await expect(discardClaim(ARTICLE, 'c-1')).rejects.toMatchObject({ status: 409 });
  });
});
