import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent, refusal } from '@/test/backend';
import { REFUSED_LINK, article, project, revision } from '@/test/projects';

import {
  createProject,
  deleteProject,
  diffRevision,
  getRevision,
  listProjects,
  listRevisions,
  nameRevision,
  openDocument,
  renameProject,
  restoreRevision,
  saveDocument,
} from './projects';

afterEach(() => vi.unstubAllGlobals());

const DOCUMENT = article('Chunk overlap, a first look', 'Overlap helps.');

const conflictBody = {
  detail: 'This article was changed somewhere else.',
  current_etag: 'etag-elsewhere',
  current_revision: revision(7),
};

describe('projects', () => {
  it('lists the projects as the server ordered them', async () => {
    const list = [project({ id: 'p-2' }), project({ id: 'p-1' })];
    const backend = fakeBackend({ '/projects': list });

    await expect(listProjects()).resolves.toEqual(list);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects' });
  });

  it('creates a project from an empty request and returns it', async () => {
    const created = project({ id: 'p-new' });
    const backend = fakeBackend({
      '/projects': () => new Response(JSON.stringify(created), { status: 201 }),
    });

    await expect(createProject({})).resolves.toEqual(created);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects', body: {} });
  });

  it('creates a project from a title and a document', async () => {
    const backend = fakeBackend({
      '/projects': () => new Response(JSON.stringify(project()), { status: 201 }),
    });

    await createProject({ title: 'Imported', document: DOCUMENT });

    expect(backend.commands[0]?.body).toEqual({ title: 'Imported', document: DOCUMENT });
  });

  it('renames a project', async () => {
    const renamed = project({ title: 'A new name' });
    const backend = fakeBackend({ '/projects/p%201': renamed });

    await expect(renameProject('p 1', 'A new name')).resolves.toEqual(renamed);
    expect(backend.commands[0]).toMatchObject({
      method: 'PATCH',
      path: '/projects/p%201',
      body: { title: 'A new name' },
    });
  });

  it('says why a title was refused', async () => {
    fakeBackend({ '/projects/p-1': () => refusal(422, 'The title cannot be empty.') });

    await expect(renameProject('p-1', ' ')).rejects.toMatchObject({
      status: 422,
      detail: 'The title cannot be empty.',
    });
  });

  it('deletes a project', async () => {
    const backend = fakeBackend({ '/projects/p-1': noContent() });

    await expect(deleteProject('p-1')).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1' });
  });

  it('fails for a project that is not this person\'s', async () => {
    fakeBackend({ '/projects/p-9': () => refusal(404, 'No such project.') });

    await expect(deleteProject('p-9')).rejects.toMatchObject({ status: 404, detail: 'No such project.' });
  });
});

describe('opening and saving a document', () => {
  it('opens the document with its etag and head revision', async () => {
    const opened = { project: project(), document: DOCUMENT, etag: 'etag-1', revision: revision(3) };
    const backend = fakeBackend({ '/projects/p-1/document': opened });

    await expect(openDocument('p-1')).resolves.toEqual(opened);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/document' });
  });

  it('saves an autosave by default and returns the new etag', async () => {
    const backend = fakeBackend({
      '/projects/p-1/document': {
        etag: 'etag-2',
        revision: revision(3),
        saved_at: '2026-03-01T10:05:00Z',
        project: project({ title: 'Chunk overlap' }),
      },
    });

    const outcome = await saveDocument('p-1', { document: DOCUMENT, baseEtag: 'etag-1' });

    expect(outcome).toEqual({
      status: 'saved',
      etag: 'etag-2',
      revision: revision(3),
      savedAt: '2026-03-01T10:05:00Z',
      project: project({ title: 'Chunk overlap' }),
    });
    expect(backend.commands[0]).toMatchObject({
      method: 'PUT',
      body: { document: DOCUMENT, base_etag: 'etag-1', checkpoint: false, force: false },
    });
  });

  it('asks for a checkpoint and for force when told to', async () => {
    const backend = fakeBackend({
      '/projects/p-1/document': {
        etag: 'etag-2',
        revision: revision(4),
        saved_at: '2026-03-01T10:05:00Z',
        project: project(),
      },
    });

    await saveDocument('p-1', { document: DOCUMENT, baseEtag: 'etag-1', checkpoint: true, force: true });

    expect(backend.commands[0]?.body).toMatchObject({ checkpoint: true, force: true });
  });

  it('returns a conflict instead of throwing when the document changed elsewhere', async () => {
    fakeBackend({ '/projects/p-1/document': () => refusal409() });

    await expect(saveDocument('p-1', { document: DOCUMENT, baseEtag: 'etag-1' })).resolves.toEqual({
      status: 'conflict',
      detail: conflictBody.detail,
      currentEtag: 'etag-elsewhere',
      currentRevision: revision(7),
    });
  });

  it('throws for a document the server will not accept', async () => {
    fakeBackend({ '/projects/p-1/document': () => refusal(422, REFUSED_LINK) });

    await expect(saveDocument('p-1', { document: DOCUMENT, baseEtag: 'etag-1' })).rejects.toMatchObject({
      status: 422,
      detail: REFUSED_LINK,
    });
  });

  it('throws when the server cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));

    await expect(saveDocument('p-1', { document: DOCUMENT, baseEtag: 'etag-1' })).rejects.toMatchObject({
      status: 0,
    });
  });
});

describe('revisions', () => {
  it('lists revisions without their documents', async () => {
    const list = [revision(2), revision(1, { is_head: false })];
    const backend = fakeBackend({ '/projects/p-1/revisions': list });

    await expect(listRevisions('p-1')).resolves.toEqual(list);
    expect(backend.requests[0]?.path).toBe('/projects/p-1/revisions');
  });

  it('reads one revision with its document', async () => {
    const detail = { ...revision(2), document: DOCUMENT };
    const backend = fakeBackend({ '/projects/p-1/revisions/2': detail });

    await expect(getRevision('p-1', 2)).resolves.toEqual(detail);
    expect(backend.requests[0]?.path).toBe('/projects/p-1/revisions/2');
  });

  it('names a revision and clears the name with null', async () => {
    const backend = fakeBackend({ '/projects/p-1/revisions/2': revision(2, { name: 'Before the rewrite' }) });

    await expect(nameRevision('p-1', 2, 'Before the rewrite')).resolves.toMatchObject({
      name: 'Before the rewrite',
    });
    await nameRevision('p-1', 2, null);

    expect(backend.commands.map((command) => command.body)).toEqual([
      { name: 'Before the rewrite' },
      { name: null },
    ]);
  });

  it('diffs against the current revision by default and against another on request', async () => {
    const diff = {
      revision: revision(2),
      against: revision(5),
      granularity: 'word',
      identical: false,
      only_formatting: false,
      summary: { words_added: 3, words_removed: 1 },
      blocks: [],
    };
    const backend = fakeBackend({ '/projects/p-1/revisions/2/diff': diff });

    await expect(diffRevision('p-1', 2)).resolves.toEqual(diff);
    await diffRevision('p-1', 2, 4);

    expect(backend.requests.map((request) => request.query.get('against'))).toEqual(['head', '4']);
  });

  it('restores a revision and returns the document that is now current', async () => {
    const backend = fakeBackend({
      '/projects/p-1/revisions/2/restore': {
        document: DOCUMENT,
        etag: 'etag-9',
        revision: revision(6, { kind: 'restored' }),
        project: project({ title: 'Restored title' }),
      },
    });

    await expect(restoreRevision('p-1', 2, 'etag-8')).resolves.toEqual({
      status: 'restored',
      document: DOCUMENT,
      etag: 'etag-9',
      revision: revision(6, { kind: 'restored' }),
      project: project({ title: 'Restored title' }),
    });
    expect(backend.commands[0]).toMatchObject({
      method: 'POST',
      body: { base_etag: 'etag-8', force: false },
    });
  });

  it('returns a conflict instead of throwing when a restore is based on an old document', async () => {
    const backend = fakeBackend({ '/projects/p-1/revisions/2/restore': () => refusal409() });

    await expect(restoreRevision('p-1', 2, 'etag-8', true)).resolves.toMatchObject({
      status: 'conflict',
      currentEtag: 'etag-elsewhere',
    });
    expect(backend.commands[0]?.body).toEqual({ base_etag: 'etag-8', force: true });
  });
});

function refusal409(): Response {
  return new Response(JSON.stringify(conflictBody), {
    status: 409,
    headers: { 'content-type': 'application/json' },
  });
}
