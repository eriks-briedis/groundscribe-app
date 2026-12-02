import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent, refusal } from '@/test/backend';
import { detailOf, linePassage, passages, source } from '@/test/sources';

import { ApiError } from './client';
import {
  deleteSource,
  getSource,
  getSourceText,
  listSegments,
  listSourceChanges,
  listSources,
  pasteSource,
  replaceSource,
  retrySource,
  searchSources,
  sourceDownloadUrl,
  updateSource,
  uploadSource,
} from './sources';

afterEach(() => vi.unstubAllGlobals());

const created = (body: unknown) => () => new Response(JSON.stringify(body), { status: 201 });

const NOTES = () => new File(['Suite: retrieval-v2. 6 of 10 tests passed.'], 'eval-run-notes.md', { type: 'text/markdown' });

describe('sources', () => {
  it('lists the sources as the server ordered them', async () => {
    const list = [source({ id: 's-1' }), source({ id: 's-2' })];
    const backend = fakeBackend({ '/projects/p-1/sources': list });

    await expect(listSources('p-1')).resolves.toEqual(list);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/sources' });
  });

  it('passes on the articles that rest on a source with the source itself', async () => {
    const detail = { ...detailOf(source({ id: 's-1' })), used_by: [{ id: 'a-1', title: 'Chunk overlap' }] };
    fakeBackend({ '/projects/p-1/sources/s-1': detail });

    await expect(getSource('p-1', 's-1')).resolves.toMatchObject({ id: 's-1', used_by: detail.used_by });
  });

  it('uploads a file as a multipart part with the role, and returns the new source', async () => {
    const added = source();
    const backend = fakeBackend({ '/projects/p-1/sources': created(added) });

    await expect(uploadSource('p-1', NOTES(), 'draft')).resolves.toEqual(added);

    expect(backend.commands[0]).toMatchObject({
      method: 'POST',
      body: { file: { name: 'eval-run-notes.md' }, role: 'draft' },
    });
  });

  it('uploads a file as a source unless told otherwise', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources': created(source()) });

    await uploadSource('p-1', NOTES());

    expect(backend.commands[0]?.body).toMatchObject({ role: 'source' });
  });

  it('carries the CSRF token on an upload and lets the browser set the multipart boundary', async () => {
    document.cookie = 'groundscribe_csrf=token-1; path=/';
    fakeBackend({ '/projects/p-1/sources': created(source()) });

    await uploadSource('p-1', NOTES());

    const sent = vi.mocked(globalThis.fetch).mock.calls[0]?.[0] as Request;
    expect(sent.headers.get('X-CSRF-Token')).toBe('token-1');
    expect(sent.headers.get('content-type')).toMatch(/^multipart\/form-data; boundary=/);
    document.cookie = 'groundscribe_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  it('says the file is too large in the server\'s words when it answers 413', async () => {
    fakeBackend({ '/projects/p-1/sources': () => refusal(413, 'Files up to 25 MB can be added.') });

    await expect(uploadSource('p-1', NOTES())).rejects.toMatchObject({
      status: 413,
      detail: 'Files up to 25 MB can be added.',
    });
  });

  it('refuses a project that already holds 200 sources with the server\'s sentence', async () => {
    fakeBackend({ '/projects/p-1/sources': () => refusal(409, 'A project holds at most 200 sources.') });

    const failure: unknown = await uploadSource('p-1', NOTES()).catch((problem: unknown) => problem);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 409, detail: 'A project holds at most 200 sources.' });
  });

  it('adds pasted text with a name, the text and a role', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources/text': created(source()) });

    await pasteSource('p-1', { name: 'Pasted notes', text: 'Four tests failed.' });

    expect(backend.commands[0]).toMatchObject({
      method: 'POST',
      body: { name: 'Pasted notes', text: 'Four tests failed.', role: 'source' },
    });
  });

  it('reports a refused paste against the field the server names', async () => {
    fakeBackend({
      '/projects/p-1/sources/text': () =>
        refusal(422, [{ loc: ['body', 'name'], msg: 'String should have at least 1 character', type: 'x' }]),
    });

    await expect(pasteSource('p-1', { name: '', text: 'x' })).rejects.toMatchObject({ status: 422, field: 'name' });
  });

  it('gets a source with its revisions', async () => {
    const detail = detailOf(source());
    fakeBackend({ '/projects/p-1/sources/s-1': detail });

    await expect(getSource('p-1', 's-1')).resolves.toEqual(detail);
  });

  it('renames a source and changes its role', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources/s-1': source({ name: 'notes.md' }) });

    await updateSource('p-1', 's-1', { name: 'notes.md', role: 'draft' });

    expect(backend.commands[0]).toMatchObject({ method: 'PATCH', body: { name: 'notes.md', role: 'draft' } });
  });

  it('deletes a source', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources/s-1': () => noContent() });

    await expect(deleteSource('p-1', 's-1')).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1/sources/s-1' });
  });

  it('replaces a source with a new file, and can rename it in the same request', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources/s-1/revisions': created(source()) });

    await replaceSource('p-1', 's-1', NOTES(), 'notes-v2.md');

    expect(backend.commands[0]).toMatchObject({
      method: 'POST',
      body: { file: { name: 'eval-run-notes.md' }, name: 'notes-v2.md' },
    });
  });

  it('sends no name when a file replaces a source without renaming it', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources/s-1/revisions': created(source()) });

    await replaceSource('p-1', 's-1', NOTES());

    expect(backend.commands[0]?.body).not.toHaveProperty('name');
  });

  it('retries reading a source', async () => {
    const backend = fakeBackend({ '/projects/p-1/sources/s-1/retry': source() });

    await retrySource('p-1', 's-1');

    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects/p-1/sources/s-1/retry' });
  });

  it('refuses a retry that does not apply with the server\'s sentence', async () => {
    fakeBackend({ '/projects/p-1/sources/s-1/retry': () => refusal(409, 'This revision has been read.') });

    await expect(retrySource('p-1', 's-1')).rejects.toMatchObject({ status: 409, detail: 'This revision has been read.' });
  });

  it('lists the passages of a revision, and asks for a page around one', async () => {
    const page = { total: 40, segments: passages(2) };
    const backend = fakeBackend({ '/projects/p-1/sources/s-1/revisions/2/segments': page });

    await expect(listSegments('p-1', 's-1', 2, { offset: 10, limit: 20 })).resolves.toEqual(page);
    await listSegments('p-1', 's-1', 2, { around: 7 });

    expect(Object.fromEntries(backend.requests[0]?.query ?? [])).toEqual({ offset: '10', limit: '20' });
    expect(Object.fromEntries(backend.requests[1]?.query ?? [])).toEqual({ around: '7' });
  });

  it('lists what changed in a revision, and says so when it is not read yet', async () => {
    const changes = { previous_ordinal: 1, added: [3], removed_count: 0 };
    fakeBackend({
      '/projects/p-1/sources/s-1/revisions/2/changes': changes,
      '/projects/p-1/sources/s-1/revisions/3/changes': () => refusal(409, 'This revision has not been read.'),
    });

    await expect(listSourceChanges('p-1', 's-1', 2)).resolves.toEqual(changes);
    await expect(listSourceChanges('p-1', 's-1', 3)).rejects.toMatchObject({ status: 409 });
  });

  it('gets the whole text of a revision', async () => {
    const text = { text: '# Notes', locator_kind: 'line', char_count: 7 };
    fakeBackend({ '/projects/p-1/sources/s-1/revisions/1/text': text });

    await expect(getSourceText('p-1', 's-1', 1)).resolves.toEqual(text);
  });

  it('gives the address a download link points at for the original of a revision', () => {
    expect(sourceDownloadUrl('p-1', 's-1', 2)).toMatch(/\/api\/projects\/p-1\/sources\/s-1\/revisions\/2\/original$/);
  });

  it('searches the passages of the sources', async () => {
    const hits = [{ source: { id: 's-1', name: 'eval-run-notes.md' }, revision_ordinal: 1, segment: linePassage(0, 'x', 1), score: 1.5 }];
    const backend = fakeBackend({ '/projects/p-1/sources/search': hits });

    await expect(searchSources('p-1', 'reranker', 5)).resolves.toEqual(hits);
    expect(Object.fromEntries(backend.requests[0]?.query ?? [])).toEqual({ q: 'reranker', limit: '5' });
  });
});
