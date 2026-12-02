import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { annotatedText, stubLayout } from '@/editor/testing';
import { WRITER, backendFor, openApp } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { claim, claimList, detail, evidence } from '@/test/claims';
import { connection } from '@/test/connections';
import {
  OPENED,
  articleBackend,
  conflictAnswer,
  documentReads,
  liveEditor,
  openEditor,
  pause,
  savedAs,
  saves,
  status,
  typeText,
  type Save,
} from '@/test/editorScreen';
import { REFUSED_LINK, article, articleOut, articleSummary, revision } from '@/test/projects';
import { source } from '@/test/sources';

import { AUTOSAVE_DELAY_MS } from './documentSaver';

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
    expect(screen.getByRole('link', { name: 'Versions' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/versions');
    expect(screen.getByRole('link', { name: 'Export' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/export');
    expect(status()).toHaveTextContent('Saved, revision 3');
    await waitFor(() => expect(document.title).toBe('Chunk overlap, a first look · GroundScribe'));
  });

  it('names the project in the header, with a way to its page and a menu to move to another article of it', async () => {
    articleBackend(undefined, {
      '/projects/p-1/articles': { articles: [articleSummary({ title: OPENED.article.title }), articleSummary({ id: 'a-2', title: 'Second look' })] },
    });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    expect(await screen.findByRole('link', { name: 'Retrieval evaluation' })).toHaveAttribute('href', '/projects/p-1');
    await user.click(screen.getByRole('button', { name: 'Switch article' }));
    const menu = screen.getByRole('menu', { name: 'Switch article' });
    expect(within(menu).getByRole('menuitem', { name: 'Chunk overlap, a first look' })).toHaveAttribute('aria-current', 'page');
    await user.click(within(menu).getByRole('menuitem', { name: 'Second look' }));

    expect(window.location.pathname).toBe('/projects/p-1/articles/a-2/editor');
  });

  it('makes a new article from the menu and opens its editor', async () => {
    const backend = articleBackend(undefined, {
      '/projects/p-1/articles': (request: RecordedRequest) =>
        request.method === 'POST' ? new Response(JSON.stringify(articleOut({ id: 'a-2', title: 'Untitled' })), { status: 201 }) : { articles: [articleSummary()] },
    });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(await screen.findByRole('button', { name: 'Switch article' }));
    await user.click(within(screen.getByRole('menu', { name: 'Switch article' })).getByRole('menuitem', { name: 'New article' }));

    await waitFor(() => expect(window.location.pathname).toBe('/projects/p-1/articles/a-2/editor'));
    expect(backend.commands).toContainEqual(expect.objectContaining({ method: 'POST', path: '/projects/p-1/articles', body: {} }));
  });

  it('has the article\'s name as the one heading of the page, outside the text box, and a region for the side panel', async () => {
    articleBackend();
    await openEditor();

    const heading = screen.getByRole('heading', { level: 1, name: 'Chunk overlap, a first look' });
    expect(screen.getByRole('main')).toContainElement(heading);
    expect(screen.getByRole('textbox', { name: 'Article' })).not.toContainElement(heading);
    expect(screen.getByRole('region', { name: 'Review' })).toContainElement(screen.getByRole('tablist', { name: 'Side panel' }));
  });

  it('shows only what exists: the rails of an article with no claims and no sources, and no evidence', async () => {
    articleBackend(undefined, { '/projects/p-1/articles/a-1/claims': claimList([]) });
    await openEditor();

    const rail = screen.getByRole('complementary');
    expect(within(rail).getByRole('heading', { name: 'Factual claims' })).toBeInTheDocument();
    expect(await within(rail).findByText('No factual claims marked yet.')).toBeInTheDocument();
    expect(within(rail).getByRole('heading', { name: 'Sources' })).toBeInTheDocument();
    expect(await within(rail).findByText('No sources yet. Drop files anywhere on this page.')).toBeInTheDocument();
    expect(within(rail).getByText('No sources yet. Add a source to check claims.')).toBeInTheDocument();
    expect(within(rail).getByRole('button', { name: 'Check now' })).toBeDisabled();
    expect(screen.queryByRole('complementary', { name: 'Evidence' })).not.toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual(['Evidence', 'Comments · 0', 'Review · 0']);
    expect(screen.getByText(/^Select a claim in the article or in the list to see its evidence\./)).toBeInTheDocument();
    expect(screen.getByText(/F8 moves to the next marked sentence or comment.*Alt\+Enter opens the one at the cursor/)).toBeInTheDocument();
  });

  it('remembers which article was opened last', async () => {
    articleBackend();
    await openEditor();

    expect(localStorage.getItem('groundscribe:last-article')).toBe('p-1/a-1');
  });

  it('shows a spinner in the page while the article is being fetched', async () => {
    const request: { answer?: (opened: OpenedDocument) => void } = {};
    backendFor(WRITER, {
      '/projects/p-1/articles/a-1/document': () => new Promise((resolve) => (request.answer = resolve)),
    });
    openApp('/projects/p-1/articles/a-1/editor');

    // Until the request is in, the only spinner is the one for the session, and there is nothing to answer yet.
    await waitFor(() => expect(request.answer).toBeDefined());
    expect(screen.getByRole('status')).toHaveTextContent('Opening the article');
    expect(screen.queryByRole('textbox', { name: 'Article' })).not.toBeInTheDocument();
    await act(async () => request.answer?.(OPENED));
    expect(await screen.findByRole('textbox', { name: 'Article' })).toBeInTheDocument();
  });

  it('says the page does not exist for an article that is not there', async () => {
    backendFor(WRITER, { '/projects/p-9/articles/a-9/document': () => refusal(404, 'No such article.') });
    openApp('/projects/p-9/articles/a-9/editor');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(localStorage.getItem('groundscribe:last-article')).toBeNull();
  });

  it('says why the article could not be opened and offers to try again', async () => {
    let up = false;
    backendFor(WRITER, {
      '/projects/p-1/articles/a-1/document': () => (up ? OPENED : refusal(500, 'Internal Server Error')),
    });
    openApp('/projects/p-1/articles/a-1/editor');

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
    articleBackend(() => refusal(422, REFUSED_LINK));
    await openEditor();

    typeText('Notes. ');
    await pause();

    expect(status()).toHaveTextContent(/^Not saved$/);
    expect(screen.getByRole('alert')).toHaveTextContent(
      `${REFUSED_LINK} Your text is still here. Copy it before reloading.`,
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
    const backend = articleBackend(undefined, { '/projects/p-1/articles/a-1': () => ({ ...OPENED.article, title: 'Overlap, revisited' }) });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    const field = screen.getByRole('textbox', { name: 'Article title' });
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.type(field, 'Overlap, revisited{Enter}');

    expect(await screen.findByRole('button', { name: 'Overlap, revisited' })).toHaveFocus();
    expect(backend.commands[0]).toMatchObject({
      method: 'PATCH',
      path: '/projects/p-1/articles/a-1',
      body: { title: 'Overlap, revisited' },
    });
  });

  it('leaves the title alone on Escape', async () => {
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    await user.type(screen.getByRole('textbox', { name: 'Article title' }), ' changed{Escape}');

    expect(screen.getByRole('button', { name: 'Chunk overlap, a first look' })).toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('says why a title was refused and keeps the field open', async () => {
    articleBackend(undefined, { '/projects/p-1/articles/a-1': () => refusal(422, 'The title cannot be empty.') });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    await user.clear(screen.getByRole('textbox', { name: 'Article title' }));
    await user.keyboard('{Enter}');

    expect(await screen.findByText('The title cannot be empty.')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article title' })).toBeInvalid();
  });
});

describe('the title in the header', () => {
  it('follows the title of the article in the answer to a save, in the header and in the tab', async () => {
    articleBackend(() => savedAs('etag-1', 4, 'Notes on Chunk overlap'));
    await openEditor();

    typeText('Notes on ');
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(screen.getByRole('button', { name: 'Notes on Chunk overlap' })).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Notes on Chunk overlap · GroundScribe'));
  });

  it('is not worked out from the text: a heading typed is not the title until the server says so', async () => {
    articleBackend(() => savedAs('etag-1', 4));
    await openEditor();

    typeText('Notes on ');
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(screen.getByRole('button', { name: 'Chunk overlap, a first look' })).toBeInTheDocument();
  });

  it('stays as it was before the first save', async () => {
    articleBackend();
    await openEditor();

    typeText('Notes on ');

    expect(screen.getByRole('button', { name: 'Chunk overlap, a first look' })).toBeInTheDocument();
  });

  it('is the renamed title after a rename, and the one the server returns after the next save', async () => {
    articleBackend(() => savedAs('etag-1', 4, 'Overlap, revisited'), {
      '/projects/p-1/articles/a-1': () => ({ ...OPENED.article, title: 'Overlap, revisited', title_is_custom: true }),
    });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole('button', { name: 'Chunk overlap, a first look' }));
    await user.clear(screen.getByRole('textbox', { name: 'Article title' }));
    await user.type(screen.getByRole('textbox', { name: 'Article title' }), 'Overlap, revisited{Enter}');
    await screen.findByRole('button', { name: 'Overlap, revisited' });
    await waitFor(() => expect(document.title).toBe('Overlap, revisited · GroundScribe'));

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
      '/projects/p-1/articles/a-1/document': (request: RecordedRequest) => (request.method === 'GET' ? served : answer(request)),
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
    expect(documentReads(backend)).toHaveLength(2);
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
    expect(documentReads(backend)).toHaveLength(2);
  });
});

describe('leaving the page', () => {
  it('sends unsaved text on the way out, without waiting for the pause', async () => {
    const backend = articleBackend();
    await openEditor();

    typeText('Notes. ');
    await userEvent.click(screen.getByRole('link', { name: 'Versions' }));

    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    expect(window.location.pathname).toBe('/projects/p-1/articles/a-1/versions');
  });
});

const MARKED: StoredDocument = {
  type: 'doc',
  content: [
    { type: 'heading', attrs: { id: 'h-1', level: 1 }, content: [{ type: 'text', text: 'Chunk overlap' }] },
    {
      type: 'paragraph',
      attrs: { id: 'p-1' },
      content: [
        { type: 'text', text: 'We moved the suite. ' },
        { type: 'text', text: '6 of 10 tests passed', marks: [{ type: 'claim', attrs: { claimId: 'c-1' } }] },
        { type: 'text', text: '. ' },
        { type: 'text', text: 'The reranker was off', marks: [{ type: 'claim', attrs: { claimId: 'c-2' } }] },
        { type: 'text', text: '.' },
      ],
    },
  ],
};

const WITH_CLAIMS: OpenedDocument = { ...OPENED, document: MARKED };

const PASSED = claim({ id: 'c-1', text: '6 of 10 tests passed', state: 'evidence_linked', evidence: [evidence()] });
const RERANKER = claim({ id: 'c-2', text: 'The reranker was off', state: 'contradicted', reason: 'The source says it was on.' });

/** An article with two marked claims, a connection and a source that was read, and a list the test can change. */
function claimsBackend(list: { current: ReturnType<typeof claimList> }, save?: Save, extra: Record<string, unknown> = {}) {
  return articleBackend(save, {
    '/projects/p-1/articles/a-1/claims': () => list.current,
    '/projects/p-1/articles/a-1/claims/c-1': () => detail(PASSED),
    '/projects/p-1/articles/a-1/claims/c-2': () => detail(RERANKER),
    '/settings/model-connection': { connection: connection() },
    '/projects/p-1/sources': [source()],
    ...extra,
  }, WITH_CLAIMS);
}

const claimText = (text: string) => within(screen.getByRole('textbox', { name: 'Article' })).getByText(text);

describe('the claims in the article', () => {
  beforeEach(() => stubLayout());

  it('draws each claim in the state the server gave it, and again when the list changes after a save', async () => {
    const list = { current: claimList([PASSED, RERANKER]) };
    claimsBackend(list);
    await openEditor();

    await waitFor(() => expect(claimText('6 of 10 tests passed')).toHaveClass('claim--evidence'));
    expect(claimText('The reranker was off')).toHaveClass('claim--contradicted');

    list.current = claimList([{ ...PASSED, state: 'needs_rechecking' }, RERANKER]);
    typeText('Notes. ');
    await pause();
    await pause(400);

    await waitFor(() => expect(claimText('6 of 10 tests passed')).toHaveClass('claim--recheck'));
  });

  it('opens the evidence panel for a claim that is clicked, with the caret where the click was', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));

    await userEvent.click(claimText('The reranker was off'));

    const panel = await screen.findByRole('complementary', { name: 'Evidence' });
    expect(within(panel).getByText('The source says it was on.')).toBeInTheDocument();
    expect(within(panel).getByText('Contradicted')).toBeInTheDocument();
    expect(claimText('The reranker was off')).toHaveClass('claim--selected');
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });

  it('shows a panel for another claim when it is clicked, and none when the panel is closed', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));

    await userEvent.click(claimText('6 of 10 tests passed'));
    const panel = await screen.findByRole('complementary', { name: 'Evidence' });
    expect(within(panel).getByText('eval-run-notes.md · revision 1 · line 3')).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole('button', { name: 'Close evidence' }));

    expect(screen.queryByRole('complementary', { name: 'Evidence' })).not.toBeInTheDocument();
    expect(claimText('6 of 10 tests passed')).not.toHaveClass('claim--selected');
  });

  it('opens the claim at the caret with Alt+Enter, and steps to the next one with F8, for the keyboard', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));
    const content = screen.getByRole('textbox', { name: 'Article' });

    act(() => liveEditor().commands.setTextSelection(1));
    fireEvent.keyDown(content, { key: 'F8' });
    fireEvent.keyDown(content, { key: 'Enter', altKey: true });
    expect(within(await screen.findByRole('complementary', { name: 'Evidence' })).getByText('6 of 10 tests passed', { selector: '.claim-summary__text' })).toBeInTheDocument();

    fireEvent.keyDown(content, { key: 'F8' });
    fireEvent.keyDown(content, { key: 'Enter', altKey: true });
    await waitFor(() =>
      expect(within(screen.getByRole('complementary', { name: 'Evidence' })).getByText('The reranker was off', { selector: '.claim-summary__text' })).toBeInTheDocument(),
    );
  });

  it('takes the keyboard into the Evidence panel when Alt+Enter opens a claim, and Escape closes it and brings the keyboard back to the claim', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));
    const content = screen.getByRole('textbox', { name: 'Article' });
    act(() => liveEditor().commands.setTextSelection(1));
    fireEvent.keyDown(content, { key: 'F8' });
    fireEvent.keyDown(content, { key: 'F8' });

    fireEvent.keyDown(content, { key: 'Enter', altKey: true });

    const panel = await screen.findByRole('complementary', { name: 'Evidence' });
    await waitFor(() => expect(panel).toHaveFocus());
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('complementary', { name: 'Evidence' })).not.toBeInTheDocument();
    expect(content).toHaveFocus();
    const { from } = liveEditor().state.selection;
    expect(liveEditor().state.doc.textBetween(from, from + 'The reranker was off'.length)).toBe('The reranker was off');
  });

  it('brings the keyboard back to the article when the Close evidence button is pressed', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));
    await userEvent.click(claimText('The reranker was off'));

    await userEvent.click(await screen.findByRole('button', { name: 'Close evidence' }));

    expect(screen.queryByRole('complementary', { name: 'Evidence' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });

  it('leaves the keyboard in the article when a claim is opened with the pointer', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));

    await userEvent.click(claimText('The reranker was off'));

    expect(await screen.findByRole('complementary', { name: 'Evidence' })).not.toHaveFocus();
  });

  it('shows the evidence in a dialog where the window is too narrow for a column', async () => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined })));
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));

    await userEvent.click(claimText('The reranker was off'));

    const dialog = await screen.findByRole('dialog', { name: 'Evidence' });
    expect(within(dialog).getByText('The source says it was on.')).toBeInTheDocument();
    expect(screen.queryByRole('complementary', { name: 'Evidence' })).not.toBeInTheDocument();

    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('goes to the next claim in a state when its row in the rail is pressed', async () => {
    claimsBackend({ current: claimList([PASSED, RERANKER]) });
    await openEditor();

    await userEvent.click(await screen.findByRole('button', { name: /^Contradicted/ }));

    const panel = await screen.findByRole('complementary', { name: 'Evidence' });
    expect(within(panel).getByText('The reranker was off')).toBeInTheDocument();
  });

  it('takes the mark out with "Not a factual claim", and the next save has no such mark', async () => {
    const list = { current: claimList([PASSED, RERANKER]) };
    const backend = claimsBackend(list);
    await openEditor();
    await waitFor(() => expect(claimText('The reranker was off')).toHaveClass('claim--contradicted'));
    await userEvent.click(claimText('The reranker was off'));

    await userEvent.click(await screen.findByRole('button', { name: 'Not a factual claim' }));

    expect(screen.queryByRole('complementary', { name: 'Evidence' })).not.toBeInTheDocument();
    // The button that was pressed went with the panel: the keyboard goes on in the article.
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
    expect(annotatedText(liveEditor()).join('')).toContain('The reranker was off.');
    expect(annotatedText(liveEditor()).join('')).not.toContain('{c-2}');
    await pause();
    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    const saved = JSON.stringify((saves(backend)[0]?.body as { document: unknown }).document);
    expect(saved).not.toContain('c-2');
    expect(saved).toContain('c-1');
  });

  it('marks a sentence a check proposed, without the writer doing anything, and saves it with the next autosave', async () => {
    const proposed = claim({
      id: 'c-9',
      text: 'We moved the suite',
      attached: false,
      origin: 'model_check',
      pending_anchor: { block_id: 'p-1', start: 0, end: 18, quote: 'We moved the suite' },
    });
    const backend = claimsBackend({ current: claimList([PASSED, RERANKER], { pending: [proposed] }) });
    await openEditor();

    await waitFor(() => expect(annotatedText(liveEditor()).join('')).toContain('We moved the suite{c-9}'));
    expect(screen.getByRole('textbox', { name: 'Article' })).not.toHaveFocus();
    await pause();

    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    expect(JSON.stringify((saves(backend)[0]?.body as { document: unknown }).document)).toContain('c-9');
  });

  it('keeps typing and saving when the claims cannot be read', async () => {
    const backend = claimsBackend({ current: claimList([]) }, undefined, { '/projects/p-1/articles/a-1/claims': () => refusal(500, 'Broken.') });
    await openEditor();

    typeText('Notes. ');
    await pause();

    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));
    expect(saves(backend)).toHaveLength(1);
  });

  it('sends the newest text before it asks for a check', async () => {
    const backend = claimsBackend({ current: claimList([PASSED, RERANKER]) }, undefined, {
      '/projects/p-1/articles/a-1/claims/check': () => new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202 }),
    });
    await openEditor();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Check now' })).toBeEnabled());

    typeText('Notes. ');
    await userEvent.click(screen.getByRole('button', { name: 'Check now' }));

    await waitFor(() => expect(backend.commands.map((command) => `${command.method} ${command.path}`)).toEqual([
      'PUT /projects/p-1/articles/a-1/document',
      'POST /projects/p-1/articles/a-1/claims/check',
    ]));
  });
});

const EMPTY_ARTICLE: OpenedDocument = { ...OPENED, document: { type: 'doc', content: [{ type: 'paragraph', attrs: { id: 'p-1' } }] } };

describe('the way to a draft', () => {
  it('is a Draft button in the header, which lets the unsaved text arrive first', async () => {
    const backend = articleBackend();
    await openEditor();

    expect(screen.getByRole('link', { name: 'Draft' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/draft');
    typeText('Notes. ');
    await userEvent.click(screen.getByRole('link', { name: 'Draft' }));

    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    expect(window.location.pathname).toBe('/projects/p-1/articles/a-1/draft');
  });

  it('lets the unsaved text arrive first when the writer leaves by the project\'s name or the Articles tab', async () => {
    const backend = articleBackend();
    await openEditor();

    typeText('Notes. ');
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Project' })).getByRole('link', { name: 'Articles' }));

    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    expect(window.location.pathname).toBe('/projects/p-1');
    // What was sent needs no safety copy, which would warn falsely on the next screen.
    expect(Object.keys(localStorage).filter((key) => key.startsWith('groundscribe:unsaved:'))).toEqual([]);
  });

  it('is a quiet line under the first line of an empty article, which goes when there is text', async () => {
    articleBackend(undefined, {}, EMPTY_ARTICLE);
    await openEditor();

    const hint = screen.getByText(/Or have one written:/);
    expect(hint).toHaveTextContent('Or have one written: draft from pointers.');
    expect(within(hint).getByRole('link', { name: 'draft from pointers' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/draft');
    typeText('A first line.');

    await waitFor(() => expect(screen.queryByText(/Or have one written:/)).not.toBeInTheDocument());
  });

  it('is not shown for an article that has text', async () => {
    articleBackend();
    await openEditor();

    expect(screen.queryByText(/Or have one written:/)).not.toBeInTheDocument();
  });

  it('is shown again when the text is deleted', async () => {
    articleBackend(undefined, {}, EMPTY_ARTICLE);
    await openEditor();
    typeText('A');
    await waitFor(() => expect(screen.queryByText(/Or have one written:/)).not.toBeInTheDocument());

    act(() => void liveEditor().commands.clearContent());

    expect(await screen.findByText(/Or have one written:/)).toBeInTheDocument();
  });
});
