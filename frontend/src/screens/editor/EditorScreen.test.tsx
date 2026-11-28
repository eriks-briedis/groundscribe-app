import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Editor as TiptapEditor } from '@tiptap/core';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument } from '@/api/projects';
import { type } from '@/editor/testing';
import { WRITER, backendFor, openApp } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { article, project, revision } from '@/test/projects';

import { AUTOSAVE_DELAY_MS } from './documentSaver';

const OPENED: OpenedDocument = {
  project: project({ id: 'p-1', title: 'Chunk overlap, a first look' }),
  document: article('Chunk overlap', 'Overlap helps.'),
  etag: 'etag-0',
  revision: revision(3),
};

const savedAs = (etag: string, ordinal: number) => ({
  etag,
  revision: revision(ordinal),
  saved_at: '2026-03-01T10:05:00Z',
});

const conflictAnswer = () =>
  new Response(
    JSON.stringify({
      detail: 'The article changed.',
      current_etag: 'etag-elsewhere',
      current_revision: revision(9),
    }),
    { status: 409, headers: { 'content-type': 'application/json' } },
  );

type Routes = Parameters<typeof backendFor>[1];
type Save = (request: RecordedRequest) => unknown;

/** The server for one article: it opens it, and answers each save as the test says. */
function articleBackend(save: Save = () => savedAs('etag-1', 4), extra: Routes = {}) {
  return backendFor(WRITER, {
    '/projects/p-1/document': (request: RecordedRequest) => (request.method === 'GET' ? OPENED : save(request)),
    ...extra,
  });
}

const saves = (backend: ReturnType<typeof articleBackend>) =>
  backend.commands.filter((command) => command.method === 'PUT');

/** The live editor behind the page, so that text is typed the way the editor itself receives it. */
function liveEditor(): TiptapEditor {
  return (screen.getByRole('textbox', { name: 'Article' }) as HTMLElement & { editor: TiptapEditor }).editor;
}

const typeText = (value: string) => act(() => type(liveEditor(), value));
const pause = (ms = AUTOSAVE_DELAY_MS) => act(async () => void vi.advanceTimersByTime(ms));
const status = () => document.querySelector('[aria-live="polite"]');

async function openEditor(path = '/projects/p-1/editor') {
  openApp(path);
  await screen.findByRole('textbox', { name: 'Article' });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('opening an article', () => {
  it('shows the article in the editor under the project\'s header', async () => {
    articleBackend();
    await openEditor();

    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Overlap helps.');
    expect(screen.getByRole('button', { name: 'Chunk overlap, a first look' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Sources' })).toHaveAttribute('href', '/projects/p-1/sources');
    expect(screen.getByRole('link', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Versions' })).toHaveAttribute('href', '/projects/p-1/versions');
    expect(screen.getByRole('link', { name: 'Export' })).toHaveAttribute('href', '/projects/p-1/export');
    expect(status()).toHaveTextContent('Saved, revision 3');
    await waitFor(() => expect(document.title).toBe('Chunk overlap, a first look · GroundScribe'));
  });

  it('shows only what exists: a Sources rail with nothing in it, and no evidence controls', async () => {
    articleBackend();
    await openEditor();

    const rail = screen.getByRole('complementary');
    expect(within(rail).getByRole('heading', { name: 'Sources' })).toBeInTheDocument();
    expect(rail).toHaveTextContent('No sources yet.');
    expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab')).not.toBeInTheDocument();
    expect(screen.queryByText(/Contradicted|Evidence-linked/)).not.toBeInTheDocument();
  });

  it('remembers which project was opened last', async () => {
    articleBackend();
    await openEditor();

    expect(localStorage.getItem('groundscribe:last-project')).toBe('p-1');
  });

  it('shows a spinner in the page while the article is being fetched', async () => {
    const request: { answer?: (opened: OpenedDocument) => void } = {};
    backendFor(WRITER, {
      '/projects/p-1/document': () => new Promise((resolve) => (request.answer = resolve)),
    });
    openApp('/projects/p-1/editor');

    // Until the request is in, the only spinner is the one for the session, and there is nothing to answer yet.
    await waitFor(() => expect(request.answer).toBeDefined());
    expect(screen.getByRole('status')).toHaveTextContent('Opening the article');
    expect(screen.queryByRole('textbox', { name: 'Article' })).not.toBeInTheDocument();
    await act(async () => request.answer?.(OPENED));
    expect(await screen.findByRole('textbox', { name: 'Article' })).toBeInTheDocument();
  });

  it('says the page does not exist for a project that is not there', async () => {
    backendFor(WRITER, { '/projects/p-9/document': () => refusal(404, 'No such project.') });
    openApp('/projects/p-9/editor');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(localStorage.getItem('groundscribe:last-project')).toBeNull();
  });

  it('says why the article could not be opened and offers to try again', async () => {
    let up = false;
    backendFor(WRITER, {
      '/projects/p-1/document': () => (up ? OPENED : refusal(500, 'Internal Server Error')),
    });
    openApp('/projects/p-1/editor');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await screen.findByRole('textbox', { name: 'Article' })).toBeInTheDocument();
  });
});

describe('the save status in the header', () => {
  it('says Unsaved changes while typing, Saving while the request runs, then the revision', async () => {
    let answer: (response: unknown) => void = () => undefined;
    const backend = articleBackend(() => new Promise((resolve) => (answer = resolve)));
    await openEditor();

    typeText('Notes. ');
    expect(status()).toHaveTextContent('Unsaved changes');
    await pause();
    expect(status()).toHaveTextContent('Saving…');
    await act(async () => answer(savedAs('etag-1', 4)));

    expect(status()).toHaveTextContent('Saved, revision 4');
    expect(saves(backend)).toHaveLength(1);
    expect(saves(backend)[0]?.body).toMatchObject({ base_etag: 'etag-0', checkpoint: false, force: false });
  });

  it('says it is retrying when the server cannot be reached, and retries when asked', async () => {
    let up = false;
    const backend = articleBackend(() => (up ? savedAs('etag-1', 4) : refusal(503, 'busy')));
    await openEditor();

    typeText('Notes. ');
    await pause();

    expect(status()).toHaveTextContent('Not saved. Retrying…');
    up = true;
    await userEvent.click(screen.getByRole('button', { name: 'Retry now' }));
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));
    expect(screen.queryByRole('button', { name: 'Retry now' })).not.toBeInTheDocument();
    expect(saves(backend)).toHaveLength(2);
  });

  it('says Not saved, with the server\'s reason and a reminder that the text is still there, when it refuses the document', async () => {
    articleBackend(() => refusal(422, 'doc.content[2]: unknown node type.'));
    await openEditor();

    typeText('Notes. ');
    await pause();

    expect(status()).toHaveTextContent(/^Not saved$/);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'doc.content[2]: unknown node type. Your text is still here. Copy it before reloading.',
    );
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Notes. ');
  });
});

describe('saving on request', () => {
  it.each([
    ['Ctrl', { ctrlKey: true }],
    ['Cmd', { metaKey: true }],
  ])('keeps a version on %s+S and keeps the browser\'s save dialog away', async (_name, modifier) => {
    const backend = articleBackend();
    await openEditor();

    typeText('Notes. ');
    let allowed = true;
    await act(async () => {
      allowed = fireEvent.keyDown(window, { key: 's', ...modifier });
    });

    expect(allowed).toBe(false);
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));
    expect(saves(backend)).toHaveLength(1);
    expect(saves(backend)[0]?.body).toMatchObject({ checkpoint: true });
  });

  it('leaves other uses of S alone', async () => {
    const backend = articleBackend();
    await openEditor();

    const allowed = fireEvent.keyDown(window, { key: 's' });

    expect(allowed).toBe(true);
    expect(saves(backend)).toHaveLength(0);
  });
});

describe('undo and redo', () => {
  it('are available only when the editor can do them', async () => {
    articleBackend();
    await openEditor();
    const undo = screen.getByRole('button', { name: 'Undo' });
    const redo = screen.getByRole('button', { name: 'Redo' });
    expect(undo).toBeDisabled();
    expect(redo).toBeDisabled();

    typeText('Notes. ');
    expect(undo).toBeEnabled();
    expect(redo).toBeDisabled();

    await userEvent.click(undo);
    expect(screen.getByRole('textbox', { name: 'Article' })).not.toHaveTextContent('Notes. ');
    expect(undo).toBeDisabled();
    expect(redo).toBeEnabled();

    await userEvent.click(redo);
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Notes. ');
    expect(undo).toBeEnabled();
  });
});

describe('renaming from the header', () => {
  it('turns the title into a field, saves on Enter and shows the new title', async () => {
    const backend = articleBackend(undefined, { '/projects/p-1': () => ({ ...OPENED.project, title: 'Overlap, revisited' }) });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    const field = screen.getByRole('textbox', { name: 'Project title' });
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.type(field, 'Overlap, revisited{Enter}');

    expect(await screen.findByRole('button', { name: 'Overlap, revisited' })).toHaveFocus();
    expect(backend.commands[0]).toMatchObject({
      method: 'PATCH',
      path: '/projects/p-1',
      body: { title: 'Overlap, revisited' },
    });
  });

  it('leaves the title alone on Escape', async () => {
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    await user.type(screen.getByRole('textbox', { name: 'Project title' }), ' changed{Escape}');

    expect(screen.getByRole('button', { name: 'Chunk overlap, a first look' })).toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('says why a title was refused and keeps the field open', async () => {
    articleBackend(undefined, { '/projects/p-1': () => refusal(422, 'The title cannot be empty.') });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    await user.clear(screen.getByRole('textbox', { name: 'Project title' }));
    await user.keyboard('{Enter}');

    expect(await screen.findByText('The title cannot be empty.')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Project title' })).toBeInvalid();
  });
});

describe('the title in the header after a save', () => {
  it('follows the first heading of the saved text, in the header and in the tab', async () => {
    articleBackend();
    await openEditor();

    typeText('Notes on ');
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(screen.getByRole('button', { name: 'Notes on Chunk overlap' })).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Notes on Chunk overlap · GroundScribe'));
  });

  it('stays as it was before the first save', async () => {
    articleBackend();
    await openEditor();

    typeText('Notes on ');

    expect(screen.getByRole('button', { name: 'Chunk overlap, a first look' })).toBeInTheDocument();
  });

  it('stays as the person named it once they rename the project', async () => {
    articleBackend(undefined, { '/projects/p-1': () => ({ ...OPENED.project, title: 'Overlap, revisited' }) });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    await user.clear(screen.getByRole('textbox', { name: 'Project title' }));
    await user.type(screen.getByRole('textbox', { name: 'Project title' }), 'Overlap, revisited{Enter}');
    await screen.findByRole('button', { name: 'Overlap, revisited' });

    typeText('Notes on ');
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(screen.getByRole('button', { name: 'Overlap, revisited' })).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Overlap, revisited · GroundScribe'));
  });
});

describe('when the article was changed elsewhere', () => {
  /** Opens the article, types, and gets the 409: another tab saved revision 9 in the meantime. */
  async function conflicted() {
    let answer: Save = conflictAnswer;
    let served = OPENED;
    const newer: OpenedDocument = {
      ...OPENED,
      document: article('Chunk overlap', 'Overlap helps, said the other tab.'),
      etag: 'etag-elsewhere',
      revision: revision(9),
    };
    const backend = backendFor(WRITER, {
      '/projects/p-1/document': (request: RecordedRequest) => (request.method === 'GET' ? served : answer(request)),
    });
    await openEditor();
    typeText('Mine. ');
    await pause();
    await screen.findByText('This article was changed somewhere else.');
    return {
      backend,
      answerSavesWith: (next: Save) => (answer = next),
      serveNewerCopy: () => (served = newer),
    };
  }

  it('warns above the sheet, says which revision, and stops saving', async () => {
    const { backend } = await conflicted();

    const banner = screen.getByText('This article was changed somewhere else.').closest('[role="status"]');
    expect(banner).toHaveTextContent(
      'Another tab or device saved a newer version (revision 9). Nothing was overwritten.',
    );
    expect(status()).toHaveTextContent('Not saved: changed elsewhere');
    typeText('More. ');
    await pause(AUTOSAVE_DELAY_MS * 4);
    expect(saves(backend)).toHaveLength(1);
  });

  it('sends this tab\'s text over the other when the person keeps theirs', async () => {
    const { backend, answerSavesWith } = await conflicted();
    answerSavesWith(() => savedAs('etag-10', 10));

    await userEvent.click(screen.getByRole('button', { name: 'Keep mine' }));

    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 10'));
    expect(saves(backend)[1]?.body).toMatchObject({ force: true });
    expect(screen.queryByText('This article was changed somewhere else.')).not.toBeInTheDocument();
  });

  it('asks before throwing this tab\'s text away, and then shows the newer version', async () => {
    const { backend, serveNewerCopy } = await conflicted();
    serveNewerCopy();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Load the newer version' }));
    const dialog = screen.getByRole('dialog', { name: 'Discard your changes in this tab?' });
    expect(backend.requests.filter((request) => request.method === 'GET' && request.path.endsWith('/document'))).toHaveLength(1);
    await user.click(within(dialog).getByRole('button', { name: 'Discard and load' }));

    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 9'));
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Overlap helps, said the other tab.');
    expect(screen.getByRole('textbox', { name: 'Article' })).not.toHaveTextContent('Mine.');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Undo' })).toBeDisabled();
    await pause(AUTOSAVE_DELAY_MS * 3);
    expect(saves(backend)).toHaveLength(1);
  });

  it('keeps the text and the warning when the person decides against discarding it', async () => {
    const { backend } = await conflicted();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Load the newer version' }));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Mine. ');
    expect(screen.getByText('This article was changed somewhere else.')).toBeInTheDocument();
    expect(backend.requests.filter((request) => request.method === 'GET' && request.path.endsWith('/document'))).toHaveLength(1);
  });
});

describe('leaving the page', () => {
  it('sends unsaved text on the way out, without waiting for the pause', async () => {
    const backend = articleBackend();
    await openEditor();

    typeText('Notes. ');
    await userEvent.click(screen.getByRole('link', { name: 'Versions' }));

    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    expect(window.location.pathname).toBe('/projects/p-1/versions');
  });
});
