import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent, refusal } from '@/test/backend';
import { REFUSED_LINK, article, articleOut, articleSummary, revision } from '@/test/projects';

import {
  createArticle,
  deleteArticle,
  diffRevision,
  duplicateArticle,
  getRevision,
  listArticles,
  listRevisions,
  nameRevision,
  openDocument,
  refOf,
  renameArticle,
  restoreRevision,
  saveDocument,
} from './articles';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

const DOCUMENT = article('Chunk overlap, a first look', 'Overlap helps.');

const conflictBody = {
  detail: 'This article was changed somewhere else.',
  current_etag: 'etag-elsewhere',
  current_revision: revision(7),
};

describe('articles', () => {
  it('names an article by its project and its own id', () => {
    expect(refOf(articleOut({ id: 'a-2', project_id: 'p-3' }))).toEqual({ projectId: 'p-3', articleId: 'a-2' });
  });

  it('lists the articles as the server ordered them', async () => {
    const list = [articleSummary({ id: 'a-2', open_comment_count: 3 }), articleSummary({ id: 'a-1' })];
    const backend = fakeBackend({ '/projects/p-1/articles': { articles: list } });

    await expect(listArticles('p-1')).resolves.toEqual(list);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/articles' });
  });

  it('creates an article from an empty request and returns it', async () => {
    const created = articleOut({ id: 'a-new' });
    const backend = fakeBackend({
      '/projects/p-1/articles': () => new Response(JSON.stringify(created), { status: 201 }),
    });

    await expect(createArticle('p-1', {})).resolves.toEqual(created);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects/p-1/articles', body: {} });
  });

  it('creates an article from a title and a document', async () => {
    const backend = fakeBackend({
      '/projects/p-1/articles': () => new Response(JSON.stringify(articleOut()), { status: 201 }),
    });

    await createArticle('p-1', { title: 'Imported', document: DOCUMENT });

    expect(backend.commands[0]?.body).toEqual({ title: 'Imported', document: DOCUMENT });
  });

  it('renames an article', async () => {
    const renamed = articleOut({ title: 'A new name', title_is_custom: true });
    const backend = fakeBackend({ '/projects/p-1/articles/a%201': renamed });

    await expect(renameArticle({ projectId: 'p-1', articleId: 'a 1' }, 'A new name')).resolves.toEqual(renamed);
    expect(backend.commands[0]).toMatchObject({
      method: 'PATCH',
      path: '/projects/p-1/articles/a%201',
      body: { title: 'A new name' },
    });
  });

  it('says why a title was refused', async () => {
    fakeBackend({ '/projects/p-1/articles/a-1': () => refusal(422, 'The title cannot be empty.') });

    await expect(renameArticle(ARTICLE, ' ')).rejects.toMatchObject({
      status: 422,
      detail: 'The title cannot be empty.',
    });
  });

  it('deletes an article', async () => {
    const backend = fakeBackend({ '/projects/p-1/articles/a-1': noContent() });

    await expect(deleteArticle(ARTICLE)).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1/articles/a-1' });
  });

  it('duplicates an article and returns the copy', async () => {
    const copy = articleOut({ id: 'a-2', title: 'Notes (copy)', title_is_custom: true });
    const backend = fakeBackend({
      '/projects/p-1/articles/a-1/duplicate': () => new Response(JSON.stringify(copy), { status: 201 }),
    });

    await expect(duplicateArticle(ARTICLE)).resolves.toEqual(copy);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects/p-1/articles/a-1/duplicate' });
  });

  it("fails for an article that is not in this person's project", async () => {
    fakeBackend({ '/projects/p-1/articles/a-9': () => refusal(404, 'No such article.') });

    await expect(deleteArticle({ projectId: 'p-1', articleId: 'a-9' })).rejects.toMatchObject({
      status: 404,
      detail: 'No such article.',
    });
  });
});

describe('opening and saving a document', () => {
  it('opens the document with its etag and head revision', async () => {
    const opened = { article: articleOut(), document: DOCUMENT, etag: 'etag-1', revision: revision(3) };
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/document': opened });

    await expect(openDocument(ARTICLE)).resolves.toEqual(opened);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/articles/a-1/document' });
  });

  it('saves an autosave by default and returns the new etag', async () => {
    const backend = fakeBackend({
      '/projects/p-1/articles/a-1/document': {
        etag: 'etag-2',
        revision: revision(3),
        saved_at: '2026-03-01T10:05:00Z',
        article: articleOut({ title: 'Chunk overlap' }),
      },
    });

    const outcome = await saveDocument(ARTICLE, { document: DOCUMENT, baseEtag: 'etag-1' });

    expect(outcome).toEqual({
      status: 'saved',
      etag: 'etag-2',
      revision: revision(3),
      savedAt: '2026-03-01T10:05:00Z',
      article: articleOut({ title: 'Chunk overlap' }),
    });
    expect(backend.commands[0]).toMatchObject({
      method: 'PUT',
      body: { document: DOCUMENT, base_etag: 'etag-1', checkpoint: false, force: false },
    });
  });

  it('asks for a checkpoint and for force when told to', async () => {
    const backend = fakeBackend({
      '/projects/p-1/articles/a-1/document': {
        etag: 'etag-2',
        revision: revision(4),
        saved_at: '2026-03-01T10:05:00Z',
        article: articleOut(),
      },
    });

    await saveDocument(ARTICLE, { document: DOCUMENT, baseEtag: 'etag-1', checkpoint: true, force: true });

    expect(backend.commands[0]?.body).toMatchObject({ checkpoint: true, force: true });
  });

  it('returns a conflict instead of throwing when the document changed elsewhere', async () => {
    fakeBackend({ '/projects/p-1/articles/a-1/document': () => refusal409() });

    await expect(saveDocument(ARTICLE, { document: DOCUMENT, baseEtag: 'etag-1' })).resolves.toEqual({
      status: 'conflict',
      detail: conflictBody.detail,
      currentEtag: 'etag-elsewhere',
      currentRevision: revision(7),
    });
  });

  it('throws for a document the server will not accept', async () => {
    fakeBackend({ '/projects/p-1/articles/a-1/document': () => refusal(422, REFUSED_LINK) });

    await expect(saveDocument(ARTICLE, { document: DOCUMENT, baseEtag: 'etag-1' })).rejects.toMatchObject({
      status: 422,
      detail: REFUSED_LINK,
    });
  });

  it('throws when the server cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));

    await expect(saveDocument(ARTICLE, { document: DOCUMENT, baseEtag: 'etag-1' })).rejects.toMatchObject({
      status: 0,
    });
  });
});

describe('revisions', () => {
  it('lists revisions without their documents', async () => {
    const list = [revision(2), revision(1, { is_head: false })];
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/revisions': list });

    await expect(listRevisions(ARTICLE)).resolves.toEqual(list);
    expect(backend.requests[0]?.path).toBe('/projects/p-1/articles/a-1/revisions');
  });

  it('reads one revision with its document', async () => {
    const detail = { ...revision(2), document: DOCUMENT };
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/revisions/2': detail });

    await expect(getRevision(ARTICLE, 2)).resolves.toEqual(detail);
    expect(backend.requests[0]?.path).toBe('/projects/p-1/articles/a-1/revisions/2');
  });

  it('names a revision and clears the name with null', async () => {
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/revisions/2': revision(2, { name: 'Before the rewrite' }) });

    await expect(nameRevision(ARTICLE, 2, 'Before the rewrite')).resolves.toMatchObject({
      name: 'Before the rewrite',
    });
    await nameRevision(ARTICLE, 2, null);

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
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/revisions/2/diff': diff });

    await expect(diffRevision(ARTICLE, 2)).resolves.toEqual(diff);
    await diffRevision(ARTICLE, 2, 4);

    expect(backend.requests.map((request) => request.query.get('against'))).toEqual(['head', '4']);
  });

  it('restores a revision and returns the document that is now current', async () => {
    const backend = fakeBackend({
      '/projects/p-1/articles/a-1/revisions/2/restore': {
        document: DOCUMENT,
        etag: 'etag-9',
        revision: revision(6, { kind: 'restored' }),
        article: articleOut({ title: 'Restored title' }),
      },
    });

    await expect(restoreRevision(ARTICLE, 2, 'etag-8')).resolves.toEqual({
      status: 'restored',
      document: DOCUMENT,
      etag: 'etag-9',
      revision: revision(6, { kind: 'restored' }),
      article: articleOut({ title: 'Restored title' }),
    });
    expect(backend.commands[0]).toMatchObject({
      method: 'POST',
      body: { base_etag: 'etag-8', force: false },
    });
  });

  it('returns a conflict instead of throwing when a restore is based on an old document', async () => {
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/revisions/2/restore': () => refusal409() });

    await expect(restoreRevision(ARTICLE, 2, 'etag-8', true)).resolves.toMatchObject({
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
