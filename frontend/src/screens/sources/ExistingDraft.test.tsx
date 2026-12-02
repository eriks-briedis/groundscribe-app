import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument } from '@/api/articles';
import { address } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { OPENED, conflictAnswer, savedAs } from '@/test/editorScreen';
import { detailOf, pagedSegments, source, sourceRevision } from '@/test/sources';
import { openSources, sourcesBackend } from '@/test/sourcesScreen';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => vi.unstubAllGlobals());

const DRAFT = source({ id: 's-6', name: 'old-draft.docx', role: 'draft' });
const DRAFT_TEXT = '# Chunk overlap\n\nOverlap helps multi-hop questions.';
const OPEN = 'Open old-draft.docx in the editor as an article';

const EMPTY: OpenedDocument = {
  ...OPENED,
  document: { type: 'doc', content: [{ type: 'paragraph', attrs: { id: 'p-1' } }] },
  etag: 'etag-empty',
};

/** The server for an article that is `current`, which saves as the test says, and the draft's text. */
function draftBackend(current: OpenedDocument, save: (request: RecordedRequest) => unknown = () => savedAs('etag-1', 4)) {
  const backend = sourcesBackend([DRAFT], {
    '/projects/p-1/articles/a-1/document': (request: RecordedRequest) => (request.method === 'GET' ? current : save(request)),
    '/projects/p-1/sources/s-6': detailOf(DRAFT),
    '/projects/p-1/sources/s-6/revisions/1/segments': pagedSegments([]),
    '/projects/p-1/sources/s-6/revisions/1/text': { text: DRAFT_TEXT, locator_kind: 'paragraph', char_count: DRAFT_TEXT.length },
  });
  return backend;
}

const saves = (backend: ReturnType<typeof draftBackend>) => backend.commands.filter((command) => command.method === 'PUT');

describe('an existing draft', () => {
  it('can be opened as the article when it was read, and only then', async () => {
    sourcesBackend([
      DRAFT,
      source({ id: 's-7', name: 'eval-run-notes.md' }),
      source({ id: 's-8', name: 'scan.docx', role: 'draft', revision: sourceRevision({ status: 'unreadable', status_detail: 'No text.' }) }),
    ]);
    await openSources();

    expect(screen.getAllByRole('button', { name: /in the editor as an article/ })).toHaveLength(1);
    expect(screen.getByRole('button', { name: OPEN })).toHaveTextContent('Open in the editor as an article');
  });

  it('becomes the article without asking when the article is empty, and opens the editor', async () => {
    const backend = draftBackend(EMPTY);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(saves(backend)).toHaveLength(1);
    expect(saves(backend)[0]?.body).toMatchObject({ base_etag: 'etag-empty', checkpoint: true, force: false });
    expect(JSON.stringify(saves(backend)[0]?.body)).toContain('Overlap helps multi-hop questions.');
    expect(saves(backend)[0]?.body).toMatchObject({ document: { content: [{ type: 'heading' }, { type: 'paragraph' }] } });
  });

  it('asks before it replaces an article that has words, and says the text stays in the history', async () => {
    const backend = draftBackend(OPENED);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    const dialog = await screen.findByRole('dialog', { name: `Replace “${OPENED.article.title}” with this draft?` });
    expect(dialog).toHaveTextContent('The current text stays in the version history and can be restored.');
    expect(saves(backend)).toHaveLength(0);
    expect(address()).toBe('/projects/p-1/sources');
  });

  it('leaves the article alone when the writer cancels', async () => {
    const backend = draftBackend(OPENED);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(saves(backend)).toHaveLength(0);
    expect(address()).toBe('/projects/p-1/sources');
  });

  it('replaces the article as a kept version when the writer agrees, and opens the editor', async () => {
    const backend = draftBackend(OPENED);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Replace the article' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
    expect(saves(backend)[0]?.body).toMatchObject({ base_etag: 'etag-0', checkpoint: true });
  });

  it('says the server\'s sentence and does nothing else when an empty article changed meanwhile', async () => {
    draftBackend(EMPTY, conflictAnswer);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    expect(await screen.findByText('The article changed.')).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/sources');
  });

  it('says the server\'s sentence in the dialog and keeps it open when the article changed meanwhile', async () => {
    draftBackend(OPENED, conflictAnswer);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Replace the article' }));

    expect(await within(screen.getByRole('dialog')).findByText('The article changed.')).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/sources');
  });

  it('says why when the draft\'s text cannot be fetched, and changes nothing', async () => {
    const backend = sourcesBackend([DRAFT], {
      '/projects/p-1/sources/s-6': detailOf(DRAFT),
      '/projects/p-1/sources/s-6/revisions/1/segments': pagedSegments([]),
      '/projects/p-1/sources/s-6/revisions/1/text': () => refusal(409, 'This revision has no text to give.'),
    });
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    expect(await screen.findByText('This revision has no text to give.')).toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });
});
