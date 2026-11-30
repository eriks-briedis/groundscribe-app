import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { DraftState } from '@/api/draft';
import type { OpenedDocument } from '@/api/projects';
import { stubLayout } from '@/editor/testing';
import { claimList } from '@/test/claims';
import { connection } from '@/test/connections';
import { fakeEventSource, noContent, type FakeStream, type RecordedRequest } from '@/test/backend';
import { delta, done, draftState, ended } from '@/test/draft';
import { OPENED, articleBackend, openEditor, saves, typeText } from '@/test/editorScreen';
import { source } from '@/test/sources';

import { PREVIEW_REFRESH_MS } from '../useStreamedText';

const RUNNING = draftState({ running_job_id: 'job-1' });
const EMPTY_PAGE: OpenedDocument = { ...OPENED, document: { type: 'doc', content: [{ type: 'paragraph', attrs: { id: 'p-1' } }] } };

beforeEach(() => {
  // Giving the focus to the editor scrolls to the caret, which needs a layout that jsdom does not have.
  stubLayout();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

interface Setup {
  article?: OpenedDocument;
  state?: DraftState;
  extra?: Parameters<typeof articleBackend>[1];
}

/** The editor of a project whose draft job the test drives through its stream. */
async function openWithDraft({ article = EMPTY_PAGE, state = RUNNING, extra = {} }: Setup = {}) {
  const stream: FakeStream = fakeEventSource();
  const backend = articleBackend(undefined, { '/projects/p-1/draft': (request: RecordedRequest) => (request.method === 'GET' ? state : noContent()), ...extra }, article);
  await openEditor();
  return { stream, backend };
}

const emit = (stream: FakeStream, ...frames: Parameters<FakeStream['emit']>[0][]) => act(() => frames.forEach((frame) => stream.emit(frame)));
const article = () => screen.getByRole('textbox', { name: 'Article' });

describe('a draft written into an empty article', () => {
  it('shows what is written meanwhile, and leaves the editor usable', async () => {
    const { stream } = await openWithDraft();
    await screen.findByText('Writing the draft…');

    await emit(stream, delta('# Notes on a failed retrieval eval\n\nThe pass'));
    await act(async () => void (await vi.advanceTimersByTimeAsync(PREVIEW_REFRESH_MS)));
    expect(screen.getByText('about 9 words so far')).toBeInTheDocument();
    const preview = screen.getByText('Show the text as it arrives');
    expect(preview.closest('details')).not.toHaveAttribute('open');
    await userEvent.click(preview);
    expect(screen.getByLabelText('The draft so far')).toHaveTextContent('# Notes on a failed retrieval eval The pass');

    typeText('Typed while it is written. ');
    expect(article()).toHaveTextContent('Typed while it is written.');
  });

  it('goes in as the article with its title, is saved as a version, and can be undone and redone', async () => {
    const { stream, backend } = await openWithDraft({ extra: { '/projects/p-1/sources': [source()], '/settings/model-connection': { connection: connection() }, '/projects/p-1/claims': claimList([]) } });
    await screen.findByText('Writing the draft…');

    await emit(stream, done({ markdown: '# Notes on a failed retrieval eval\n\nThe pass rate hid the failure.', words: 11 }), ended('succeeded'));

    expect((await screen.findByText('Draft inserted.')).closest('.banner__message')).toHaveTextContent('Draft inserted. 11 words. Undo brings back the empty page.');
    expect(within(article()).getByRole('heading', { name: 'Notes on a failed retrieval eval' })).toBeInTheDocument();
    expect(screen.queryByText(/Or have one written:/)).not.toBeInTheDocument();
    await waitFor(() => expect(saves(backend).some((save) => (save.body as { checkpoint: boolean }).checkpoint)).toBe(true));
    expect(saves(backend).filter((save) => (save.body as { checkpoint: boolean }).checkpoint)).toHaveLength(1);
    await waitFor(() => expect(backend.commands.some((command) => command.path === '/projects/p-1/claims/check')).toBe(true));
    expect(backend.commands.find((command) => command.path === '/projects/p-1/claims/check')?.body).toMatchObject({ scope: 'all' });

    await userEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(article()).not.toHaveTextContent('Notes on a failed retrieval eval');
    expect(await screen.findByText(/Or have one written:/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Redo' }));
    expect(within(article()).getByRole('heading', { name: 'Notes on a failed retrieval eval' })).toBeInTheDocument();
  });

  it('starts no check when there are no sources', async () => {
    const { stream, backend } = await openWithDraft();

    await emit(stream, done(), ended('succeeded'));
    await screen.findByText(/Draft inserted\./);
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));

    expect(backend.commands.some((command) => command.path === '/projects/p-1/claims/check')).toBe(false);
  });

  it('says when not all the text of the sources fitted, and goes when dismissed', async () => {
    const { stream } = await openWithDraft();

    await emit(stream, done({ sources_cut: true }), ended('succeeded'));

    expect(await screen.findByText(/Not all source text fitted, so the draft may miss parts of your sources\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText(/Draft inserted\./)).not.toBeInTheDocument();
  });

  it('is stopped from the panel, and nothing is written into the article', async () => {
    const { stream, backend } = await openWithDraft();
    await screen.findByText('Writing the draft…');

    await userEvent.click(screen.getByRole('button', { name: 'Stop' }));

    await waitFor(() => expect(screen.queryByText('Writing the draft…')).not.toBeInTheDocument());
    expect(backend.commands.filter((command) => command.method === 'DELETE')).toHaveLength(1);
    expect(stream.closed()).toBe(true);
    expect(article()).not.toHaveTextContent('Notes on a failed retrieval eval');
  });
});

describe('a draft that is done when the article has text', () => {
  async function readyDraft() {
    const opened = await openWithDraft({ article: OPENED });
    await emit(opened.stream, done({ markdown: '# A drafted title\n\nA drafted paragraph.', words: 5 }), ended('succeeded'));
    expect(await screen.findByText('The draft is ready (5 words).')).toBeInTheDocument();
    return opened;
  }

  it('links to the model calls of the draft that was written', async () => {
    await readyDraft();

    expect(screen.getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', expect.stringMatching(/^\/projects\/p-1\/model-calls\?job=job-/));
  });

  it('is offered with three choices and does not change the article by itself', async () => {
    await readyDraft();

    expect(screen.getByRole('button', { name: 'Replace the article' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add it below' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Discard' })).toBeInTheDocument();
    expect(article()).toHaveTextContent('Overlap helps.');
    expect(article()).not.toHaveTextContent('A drafted paragraph.');
  });

  it('adds the draft below, after what is there', async () => {
    await readyDraft();

    await userEvent.click(screen.getByRole('button', { name: 'Add it below' }));

    await screen.findByText(/Draft added below\./);
    expect(article()).toHaveTextContent('Overlap helps.');
    expect(article()).toHaveTextContent('A drafted paragraph.');
    expect(article().textContent?.indexOf('Overlap helps.')).toBeLessThan(article().textContent?.indexOf('A drafted paragraph.') ?? 0);
  });

  it('replaces the article after keeping the text it had as a version', async () => {
    const { backend } = await readyDraft();

    await userEvent.click(screen.getByRole('button', { name: 'Replace the article' }));

    await screen.findByText(/Draft inserted\./);
    expect(article()).not.toHaveTextContent('Overlap helps.');
    expect(within(article()).getByRole('heading', { name: 'A drafted title' })).toBeInTheDocument();
    const kept = saves(backend).filter((save) => (save.body as { checkpoint: boolean }).checkpoint);
    expect(kept.length).toBeGreaterThanOrEqual(1);
    expect(JSON.stringify(kept[0]?.body)).toContain('Overlap helps.');
  });

  it('is thrown away on request', async () => {
    await readyDraft();

    await userEvent.click(screen.getByRole('button', { name: 'Discard' }));

    expect(screen.queryByText('The draft is ready (5 words).')).not.toBeInTheDocument();
    expect(article()).not.toHaveTextContent('A drafted paragraph.');
    expect(localStorage.getItem('groundscribe:draft-handled:p-1')).toBe('job-1');
  });
});

describe('a draft that stopped', () => {
  it('says why, in the server\'s words, with the way back to the brief', async () => {
    const { stream } = await openWithDraft();

    await emit(stream, ended('failed', 'The model connection refused the request.'));

    expect(await screen.findByText('The model connection refused the request.')).toBeInTheDocument();
    expect(screen.getByText('No draft was written.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Try again' })).toHaveAttribute('href', '/projects/p-1/draft');
    expect(screen.getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', expect.stringMatching(/^\/projects\/p-1\/model-calls\?job=job-/));
  });
});

