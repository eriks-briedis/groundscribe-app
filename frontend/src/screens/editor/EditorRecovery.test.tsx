/**
 * Text that was typed and never saved must come back: whatever ended the visit
 * (a session, a connection, a closed tab), the next visit starts from it.
 */
import { act, cleanup, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SESSION_CHANNEL } from '@/app/sessionChannel';
import { navigate } from '@/app/router';
import { WRITER, WRITER2, address, backendFor } from '@/test/app';
import { ownBackup, plantBackup } from '@/test/backups';
import { refusal, type RecordedRequest } from '@/test/backend';
import { OPENED, articleBackend, conflictAnswer, openEditor, pause, savedAs, saves, status, typeText } from '@/test/editorScreen';
import { article, articleOut, revision } from '@/test/projects';

import { AUTOSAVE_DELAY_MS, BACKUP_DELAY_MS } from './documentSaver';
import { listBackups, writeBackup } from './localBackup';

const BROUGHT_BACK = 'Changes that had not been saved were brought back from this browser.';
const KEPT = article('Chunk overlap', 'Typed before the visit ended.');

const USER = WRITER.id;
const keep = (baseEtag = 'etag-0') => writeBackup(USER, 'a-1', { baseEtag, document: KEPT });
/** Every copy this browser keeps for the writer's article, whichever tab wrote it. */
const copies = () => listBackups(USER, 'a-1').map((backup) => backup.document);
const body = () => screen.getByRole('textbox', { name: 'Article' });
const goTo = (path: string) => act(() => navigate(path));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState(null, '', '/');
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('opening an article this browser has no unsaved text for', () => {
  it('shows no banner', async () => {
    articleBackend();
    await openEditor();

    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    expect(screen.queryByText(/never saved/)).not.toBeInTheDocument();
  });

  it('forgets a copy that is the article as it is, without a word', async () => {
    writeBackup(USER, 'a-1', { baseEtag: 'etag-old', document: OPENED.document });
    articleBackend();
    await openEditor();

    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    expect(copies()).toEqual([]);
  });

  it('opens as usual when the browser has no storage at all', async () => {
    vi.stubGlobal('localStorage', undefined);
    articleBackend();
    await openEditor();

    expect(status()).toHaveTextContent('Saved, revision 3');
  });
});

describe('opening the one article of a project that was made before projects held several', () => {
  it('brings back the text kept under the project\'s id, which is the article\'s', async () => {
    plantBackup(USER, 'p-1', 'tab-b', { baseEtag: 'etag-0', document: KEPT, storedAt: '2026-03-01T09:00:00.000Z' });
    articleBackend(undefined, { '/projects/p-1/articles/p-1/document': { ...OPENED, article: articleOut({ id: 'p-1' }) } });
    await openEditor('/projects/p-1/articles/p-1/editor');

    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });
});

describe('opening an article for which an earlier version of the app kept text', () => {
  it('brings that text back as well, whoever is signed in', async () => {
    localStorage.setItem(
      'groundscribe:unsaved:a-1',
      JSON.stringify({ version: 1, baseEtag: 'etag-0', document: KEPT, storedAt: '2026-03-01T09:00:00.000Z' }),
    );
    articleBackend();
    await openEditor();

    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });
});

describe('opening an article with text that was edited from the version the server still has', () => {
  it('shows that text, says where it came from, and saves it by itself', async () => {
    keep();
    const backend = articleBackend();
    await openEditor();

    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(body()).not.toHaveTextContent('Overlap helps.');
    expect(screen.getByText(BROUGHT_BACK).closest('[role="status"]')).toBeInTheDocument();
    expect(status()).toHaveTextContent('Unsaved changes');
    expect(saves(backend)).toHaveLength(0);

    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(saves(backend)).toHaveLength(1);
    expect(saves(backend)[0]?.body).toMatchObject({ document: KEPT, base_etag: 'etag-0', checkpoint: false, force: false });
    expect(ownBackup(USER, 'a-1')).toBeNull();
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });

  it('takes the notice away when it is dismissed, and keeps the text and saves it', async () => {
    keep();
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    const banner = screen.getByText(BROUGHT_BACK).closest('[role="status"]') as HTMLElement;
    await user.click(within(banner).getByRole('button', { name: 'Dismiss' }));

    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    expect(body()).toHaveTextContent('Typed before the visit ended.');
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));
    expect(saves(backend)[0]?.body).toMatchObject({ document: KEPT });
  });

  it('asks first, and then goes back to the saved version and sends nothing', async () => {
    keep();
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    const dialog = screen.getByRole('dialog', { name: 'Discard the recovered changes?' });
    expect(dialog).toHaveAccessibleDescription('The article goes back to the last saved version.');
    await user.click(within(dialog).getByRole('button', { name: 'Discard' }));

    expect(body()).toHaveTextContent('Overlap helps.');
    expect(body()).not.toHaveTextContent('Typed before the visit ended.');
    expect(status()).toHaveTextContent('Saved, revision 3');
    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(copies()).toEqual([]);
    await pause(AUTOSAVE_DELAY_MS * 3);
    expect(saves(backend)).toHaveLength(0);
  });

  it('keeps everything when the person decides against discarding', async () => {
    keep();
    articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
    expect(copies()).toEqual([KEPT]);
  });
});

describe('opening an article that was changed on the server after the text was typed', () => {
  const OLD = 'etag-old';

  it('shows the article as it is, and says what the browser holds, without loading it or saving anything', async () => {
    keep(OLD);
    vi.setSystemTime(Date.now() + 2 * 3600 * 1000);
    const backend = articleBackend();
    await openEditor();

    expect(body()).toHaveTextContent('Overlap helps.');
    expect(body()).not.toHaveTextContent('Typed before the visit ended.');
    const banner = screen.getByText(/This browser has changes from/).closest('[role="status"]');
    expect(banner).toHaveTextContent('This browser has changes from 2 hours ago that were never saved, and the article has been changed since.');
    expect(within(banner as HTMLElement).getByRole('button', { name: 'Open my unsaved version' })).toBeInTheDocument();
    expect(within(banner as HTMLElement).getByRole('button', { name: 'Discard them' })).toBeInTheDocument();
    expect(status()).toHaveTextContent('Saved, revision 3');
    await pause(AUTOSAVE_DELAY_MS * 3);
    expect(saves(backend)).toHaveLength(0);
    expect(copies()).toEqual([KEPT]);
  });

  it('puts the person\'s text in the editor on request, and saves it on top as a version of its own', async () => {
    keep(OLD);
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Open my unsaved version' }));

    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
    expect(screen.queryByText(/This browser has changes from/)).not.toBeInTheDocument();
    expect(status()).toHaveTextContent('Unsaved changes');
    expect(screen.getByRole('button', { name: 'Undo' })).toBeEnabled();
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(saves(backend)).toHaveLength(1);
    expect(saves(backend)[0]?.body).toMatchObject({ base_etag: 'etag-0', checkpoint: true, force: false });
    expect(copies()).toEqual([]);
  });

  it('can still be discarded after it was opened', async () => {
    keep(OLD);
    articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole('button', { name: 'Open my unsaved version' }));

    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Discard' }));

    expect(body()).toHaveTextContent('Overlap helps.');
    expect(status()).toHaveTextContent('Saved, revision 3');
    expect(copies()).toEqual([]);
  });

  it('asks first, then clears the copy and leaves the article in the editor as it is', async () => {
    keep(OLD);
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    const dialog = screen.getByRole('dialog', { name: 'Discard the recovered changes?' });
    expect(dialog).toHaveAccessibleDescription('The article goes back to the last saved version.');
    await user.click(within(dialog).getByRole('button', { name: 'Discard' }));

    expect(screen.queryByText(/This browser has changes from/)).not.toBeInTheDocument();
    expect(body()).toHaveTextContent('Overlap helps.');
    expect(copies()).toEqual([]);
    expect(saves(backend)).toHaveLength(0);
  });

  it('keeps the copy of text typed since in the editor when the old one is discarded', async () => {
    keep(OLD);
    articleBackend(() => refusal(503, 'busy'));
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    typeText('Newer. ');

    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Discard' }));
    await pause(BACKUP_DELAY_MS);

    expect(body()).toHaveTextContent('Newer. ');
    expect(copies()).toHaveLength(1);
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain('Newer. ');
  });

  it('stays until the person chooses, however much they type', async () => {
    keep(OLD);
    articleBackend();
    await openEditor();

    typeText('More. ');
    await pause(AUTOSAVE_DELAY_MS * 2);

    expect(screen.getByText(/This browser has changes from/)).toBeInTheDocument();
  });
});

describe('the safety copy while writing', () => {
  it('is kept shortly after typing, and gone once the text is saved', async () => {
    articleBackend();
    await openEditor();

    typeText('Notes. ');
    await pause(BACKUP_DELAY_MS);
    expect(ownBackup(USER, 'a-1')).toMatchObject({ baseEtag: 'etag-0' });
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain('Notes. ');
    await pause(AUTOSAVE_DELAY_MS);
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(ownBackup(USER, 'a-1')).toBeNull();
  });

  it('stays while the server cannot be reached', async () => {
    articleBackend(() => refusal(503, 'busy'));
    await openEditor();

    typeText('Notes. ');
    await pause();

    expect(status()).toHaveTextContent('Not saved. Retrying…');
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain('Notes. ');
  });

  it('warns, under the status, when the browser cannot keep it, and not otherwise', async () => {
    const warning = 'This browser cannot keep a safety copy. Do not close the tab until it says Saved.';
    let up = false;
    articleBackend(() => (up ? savedAs('etag-1', 4) : refusal(503, 'busy')));
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });
    await openEditor();
    expect(screen.queryByText(warning)).not.toBeInTheDocument();

    typeText('Notes. ');
    await pause(BACKUP_DELAY_MS);
    expect(screen.getByText(warning)).toBeInTheDocument();
    await pause(AUTOSAVE_DELAY_MS);
    await screen.findByText('Not saved. Retrying…');
    expect(screen.getByText(warning)).toBeInTheDocument();
    up = true;
    await userEvent.click(screen.getByRole('button', { name: 'Retry now' }));

    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));
    expect(screen.queryByText(warning)).not.toBeInTheDocument();
  });

  it('does not warn while a save is under way', async () => {
    const warning = 'This browser cannot keep a safety copy.';
    articleBackend(() => new Promise(() => undefined));
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });
    await openEditor();

    typeText('Notes. ');
    await pause();

    expect(status()).toHaveTextContent('Saving…');
    expect(screen.queryByText(new RegExp(warning))).not.toBeInTheDocument();
  });
});

describe('the session ends while there is unsaved text', () => {
  const typed = 'Notes on Chunk overlap';

  /** A server whose saves are refused as signed out until the writer has signed in again. */
  function lapsingBackend() {
    const state = { signedIn: true };
    const backend = backendFor(WRITER, {
      '/projects/p-1/articles/a-1/document': (request: RecordedRequest) => {
        if (request.method === 'GET') return OPENED;
        return state.signedIn ? refusal(401, 'You are not signed in.') : savedAs('etag-1', 4);
      },
      '/auth/sign-in': () => {
        state.signedIn = false;
        return WRITER;
      },
    });
    return backend;
  }

  async function signInAgain() {
    await userEvent.type(await screen.findByLabelText('Sign-in name'), 'writer');
    await userEvent.type(screen.getByLabelText('Password'), 'a long passphrase{Enter}');
  }

  it('is refused on save, goes to sign-in, and comes back after signing in, to be saved by the next autosave', async () => {
    const backend = lapsingBackend();
    await openEditor();

    typeText('Notes on ');
    await pause();

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(address()).toBe('/sign-in?next=%2Fprojects%2Fp-1%2Farticles%2Fa-1%2Feditor');
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain(typed);
    await signInAgain();

    await screen.findByRole('textbox', { name: 'Article' });
    expect(address()).toBe('/projects/p-1/articles/a-1/editor');
    expect(body()).toHaveTextContent(typed);
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
    expect(status()).toHaveTextContent('Unsaved changes');
    const before = saves(backend).length;
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(saves(backend)).toHaveLength(before + 1);
    expect(JSON.stringify(saves(backend).at(-1)?.body)).toContain(typed);
    expect(saves(backend).at(-1)?.body).toMatchObject({ base_etag: 'etag-0' });
    expect(ownBackup(USER, 'a-1')).toBeNull();
  });

  it('is told by another tab that signed out, and still comes back after signing in', async () => {
    lapsingBackend();
    await openEditor();
    typeText('Notes on ');
    const other = new BroadcastChannel(SESSION_CHANNEL);

    other.postMessage('signed-out');
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    other.close();
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain(typed);
    await signInAgain();
    // Signing out elsewhere is not a lapse, so sign-in does not lead back by itself.
    await screen.findByRole('heading', { name: 'Projects' });
    goTo('/projects/p-1/articles/a-1/editor');

    await screen.findByRole('textbox', { name: 'Article' });
    expect(body()).toHaveTextContent(typed);
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });

  it('is kept when the writer leaves the editor with the server out of reach and then signs out', async () => {
    const state = { up: false };
    backendFor(WRITER, {
      '/projects/p-1/articles/a-1/document': (request: RecordedRequest) => {
        if (request.method === 'GET') return OPENED;
        return state.up ? savedAs('etag-1', 4) : refusal(503, 'busy');
      },
      '/auth/sign-out': () => new Response(null, { status: 204 }),
      '/auth/sign-in': () => WRITER,
    });
    await openEditor();
    typeText('Notes on ');

    await userEvent.click(screen.getByRole('link', { name: 'GroundScribe' }));
    await screen.findByRole('heading', { name: 'Projects' });
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    await screen.findByRole('heading', { name: 'Sign in' });
    await signInAgain();
    await screen.findByRole('heading', { name: 'Projects' });
    state.up = true;
    goTo('/projects/p-1/articles/a-1/editor');

    await screen.findByRole('textbox', { name: 'Article' });
    expect(body()).toHaveTextContent(typed);
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });
});

describe('leaving the editor for another screen', () => {
  it.each([
    ['Versions', '/projects/p-1/articles/a-1/versions'],
    ['Export', '/projects/p-1/articles/a-1/export'],
  ])('lets the text reach the server before %s opens, and shows that it is waiting', async (name, path) => {
    let answer: (response: unknown) => void = () => undefined;
    const backend = articleBackend(() => new Promise((resolve) => (answer = resolve)), {
      '/projects/p-1/articles/a-1/revisions': [],
    });
    await openEditor();
    typeText('Notes. ');

    await userEvent.click(screen.getByRole('link', { name }));

    expect(screen.getByRole('link', { name: 'Saving…' })).toHaveAttribute('aria-busy', 'true');
    expect(address()).toBe('/projects/p-1/articles/a-1/editor');
    expect(saves(backend)).toHaveLength(1);
    await act(async () => answer(savedAs('etag-1', 4)));
    await waitFor(() => expect(address()).toBe(path));
    expect(saves(backend)).toHaveLength(1);
  });

  it('opens the screen anyway when the text could not be saved', async () => {
    articleBackend(() => refusal(503, 'busy'));
    await openEditor();
    typeText('Notes. ');

    await userEvent.click(screen.getByRole('link', { name: 'Export' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/export'));
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain('Notes. ');
  });

  it('opens the screen after three seconds when the server does not answer', async () => {
    articleBackend(() => new Promise(() => undefined));
    await openEditor();
    typeText('Notes. ');

    await userEvent.click(screen.getByRole('link', { name: 'Versions' }));
    await pause(2900);
    expect(address()).toBe('/projects/p-1/articles/a-1/editor');
    await pause(200);

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/versions'));
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain('Notes. ');
  });

  it('does not wait, or change the link, when everything is saved', async () => {
    const backend = articleBackend();
    await openEditor();

    await userEvent.click(screen.getByRole('link', { name: 'Versions' }));

    expect(address()).toBe('/projects/p-1/articles/a-1/versions');
    expect(saves(backend)).toHaveLength(0);
  });
});

describe('unsaved text that belongs to somebody else', () => {
  it('is not offered to another writer on the same browser, and is offered to its writer again later', async () => {
    keep();
    articleBackend(undefined, {}, OPENED, WRITER2);
    await openEditor();

    expect(body()).toHaveTextContent('Overlap helps.');
    expect(body()).not.toHaveTextContent('Typed before the visit ended.');
    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    typeText('Second writer. ');
    await pause(BACKUP_DELAY_MS);
    expect(copies()).toEqual([KEPT]);
    expect(listBackups(WRITER2.id, 'a-1')).toHaveLength(1);

    cleanup();
    articleBackend();
    await openEditor();

    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });
});

describe('several unsaved versions of one article', () => {
  const ago = (hours: number) => new Date(Date.now() - hours * 3600_000).toISOString();
  const typed = (text: string) => article('Chunk overlap', text);

  /** Newest first: this one is edited from the article as it is; the others are older. */
  function plantThree(newestBase = 'etag-0') {
    plantBackup(USER, 'a-1', 'tab-b', { baseEtag: newestBase, document: typed('The newest text.'), storedAt: ago(1) });
    plantBackup(USER, 'a-1', 'tab-c', { baseEtag: 'etag-old', document: typed('An older text from another tab.'), storedAt: ago(5) });
    plantBackup(USER, 'a-1', 'held-1', { baseEtag: 'etag-old', document: typed('The oldest text that was set aside.'), storedAt: ago(30) });
  }

  const banner = () => screen.getByText(BROUGHT_BACK).closest('[role="status"]') as HTMLElement;

  it('brings back the newest, and says how many older ones there are, when the newest is edited from the article as it is', async () => {
    plantThree();
    articleBackend();
    await openEditor();

    expect(body()).toHaveTextContent('The newest text.');
    expect(banner()).toHaveTextContent('There are 2 older unsaved versions in this browser as well.');
    expect(within(banner()).getByRole('button', { name: 'Show them' })).toBeInTheDocument();
  });

  it('offers the newest, and says how many older ones there are, when the article has changed since', async () => {
    plantThree('etag-old');
    articleBackend();
    await openEditor();

    expect(body()).toHaveTextContent('Overlap helps.');
    const warning = screen.getByText(/This browser has changes from/).closest('[role="status"]') as HTMLElement;
    expect(warning).toHaveTextContent('There are 2 older unsaved versions in this browser as well.');
    expect(within(warning).getByRole('button', { name: 'Open my unsaved version' })).toBeInTheDocument();
    expect(within(warning).getByRole('button', { name: 'Show them' })).toBeInTheDocument();
  });

  it('says "There is 1 older unsaved version" for one, and says nothing about older ones when there are none', async () => {
    plantBackup(USER, 'a-1', 'tab-b', { baseEtag: 'etag-0', document: typed('The newest text.'), storedAt: ago(1) });
    plantBackup(USER, 'a-1', 'tab-c', { baseEtag: 'etag-0', document: typed('Older.'), storedAt: ago(2) });
    articleBackend();
    await openEditor();

    expect(banner()).toHaveTextContent('There is 1 older unsaved version in this browser as well.');
    cleanup();
    localStorage.clear();
    plantBackup(USER, 'a-1', 'tab-b', { baseEtag: 'etag-0', document: typed('The newest text.'), storedAt: ago(1) });
    articleBackend();
    await openEditor();

    expect(banner()).not.toHaveTextContent('older unsaved');
    expect(screen.queryByRole('button', { name: 'Show them' })).not.toBeInTheDocument();
  });

  it('drops the copies that are the article as it is, and counts the rest', async () => {
    plantBackup(USER, 'a-1', 'tab-b', { baseEtag: 'etag-0', document: typed('The newest text.'), storedAt: ago(1) });
    plantBackup(USER, 'a-1', 'tab-c', { baseEtag: 'etag-0', document: OPENED.document, storedAt: ago(2) });
    plantBackup(USER, 'a-1', 'tab-d', { baseEtag: 'etag-0', document: OPENED.document, storedAt: ago(3) });
    articleBackend();
    await openEditor();

    expect(banner()).not.toHaveTextContent('older unsaved');
    expect(copies()).toEqual([typed('The newest text.')]);
  });

  it('lists each version in a dialog, newest first, with when it was kept, how it begins and how long it is', async () => {
    plantThree();
    plantBackup(USER, 'a-1', 'tab-e', {
      baseEtag: 'etag-old',
      document: typed('word '.repeat(30)),
      storedAt: ago(40),
    });
    articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(within(banner()).getByRole('button', { name: 'Show them' }));

    const dialog = screen.getByRole('dialog', { name: 'Unsaved versions in this browser' });
    const rows = within(dialog).getAllByRole('listitem');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent('5 hours ago');
    expect(rows[0]).toHaveTextContent('Chunk overlap An older text from another tab.');
    expect(rows[0]).toHaveTextContent('8 words');
    expect(rows[1]).toHaveTextContent('yesterday');
    expect(rows[1]).toHaveTextContent('The oldest text that was set aside.');
    expect(rows[2]).toHaveTextContent(`Chunk overlap ${'word '.repeat(30)}`.slice(0, 80).trimEnd() + '…');
    expect(rows[2]).toHaveTextContent('32 words');
    for (const row of rows) {
      expect(within(row).getByRole('button', { name: 'Open this version' })).toBeInTheDocument();
      expect(within(row).getByRole('button', { name: 'Delete' })).toBeInTheDocument();
    }
  });

  it('puts the chosen version in the editor to be saved on top as a version of its own, and keeps what was in the editor', async () => {
    plantThree();
    const backend = articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(within(banner()).getByRole('button', { name: 'Show them' }));

    const rows = within(screen.getByRole('dialog')).getAllByRole('listitem');
    await user.click(within(rows[0] as HTMLElement).getByRole('button', { name: 'Open this version' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(body()).toHaveTextContent('An older text from another tab.');
    expect(status()).toHaveTextContent('Unsaved changes');
    expect(screen.getByRole('button', { name: 'Undo' })).toBeEnabled();
    expect(banner()).toHaveTextContent('There are 2 older unsaved versions in this browser as well.');
    expect(JSON.stringify(copies())).toContain('The newest text.');
    expect(JSON.stringify(copies())).toContain('An older text from another tab.');
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(saves(backend)).toHaveLength(1);
    expect(saves(backend)[0]?.body).toMatchObject({
      document: typed('An older text from another tab.'),
      base_etag: 'etag-0',
      checkpoint: true,
      force: false,
    });
    expect(JSON.stringify(copies())).toContain('The newest text.');
    expect(JSON.stringify(copies())).toContain('The oldest text that was set aside.');
  });

  it('deletes only the version whose Delete was pressed, and says how many are left', async () => {
    plantThree();
    articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(within(banner()).getByRole('button', { name: 'Show them' }));
    const dialog = screen.getByRole('dialog');

    await user.click(within(within(dialog).getAllByRole('listitem')[0] as HTMLElement).getByRole('button', { name: 'Delete' }));

    expect(within(dialog).getAllByRole('listitem')).toHaveLength(1);
    expect(dialog).not.toHaveTextContent('An older text from another tab.');
    expect(JSON.stringify(copies())).not.toContain('An older text from another tab.');
    expect(JSON.stringify(copies())).toContain('The oldest text that was set aside.');
    expect(JSON.stringify(copies())).toContain('The newest text.');
    expect(banner()).toHaveTextContent('There is 1 older unsaved version in this browser as well.');

    await user.click(within(within(dialog).getByRole('listitem')).getByRole('button', { name: 'Delete' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(banner()).not.toHaveTextContent('older unsaved');
    expect(copies()).toEqual([typed('The newest text.')]);
  });

  it('deletes nothing by closing the dialog', async () => {
    plantThree();
    articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(within(banner()).getByRole('button', { name: 'Show them' }));

    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(copies()).toHaveLength(3);
  });

  it('keeps the older versions in view, and in storage, when the newest is discarded', async () => {
    plantThree();
    articleBackend();
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(within(banner()).getByRole('button', { name: 'Discard them' }));
    const dialog = screen.getByRole('dialog', { name: 'Discard the recovered changes?' });
    expect(dialog).toHaveAccessibleDescription(
      'The article goes back to the last saved version. The older unsaved versions stay in this browser.',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Discard' }));

    expect(body()).toHaveTextContent('Overlap helps.');
    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    const notice = screen.getByText('There are 2 unsaved versions of this article in this browser.').closest('[role="status"]');
    expect(within(notice as HTMLElement).getByRole('button', { name: 'Show them' })).toBeInTheDocument();
    expect(copies()).toHaveLength(2);
    expect(JSON.stringify(copies())).not.toContain('The newest text.');
  });
});

describe('a copy that is waiting for a choice while the writer types', () => {
  it('is not overwritten: after a reload the new text and the older copy are both there', async () => {
    keep('etag-old');
    articleBackend(() => new Promise(() => undefined));
    await openEditor();

    typeText('More. ');
    await pause(BACKUP_DELAY_MS);

    expect(copies()).toHaveLength(2);
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).toContain('More. ');
    expect(JSON.stringify(ownBackup(USER, 'a-1')?.document)).not.toContain('Typed before the visit ended.');
    cleanup();
    articleBackend(() => new Promise(() => undefined));
    await openEditor();

    expect(body()).toHaveTextContent('More. ');
    const banner = screen.getByText(BROUGHT_BACK).closest('[role="status"]') as HTMLElement;
    expect(banner).toHaveTextContent('There is 1 older unsaved version in this browser as well.');
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(within(banner).getByRole('button', { name: 'Show them' }));
    expect(within(screen.getByRole('dialog')).getByRole('listitem')).toHaveTextContent('Typed before the visit ended.');
  });

  it('is moved aside as soon as the article opens, before anything is typed', async () => {
    keep('etag-old');
    articleBackend();
    await openEditor();

    expect(ownBackup(USER, 'a-1')).toBeNull();
    expect(copies()).toEqual([KEPT]);
  });
});

describe('giving up recovered text that was saved in the meantime', () => {
  const restoreAnswer = () => ({
    document: OPENED.document,
    etag: 'etag-2',
    revision: revision(5, { kind: 'restored' }),
    article: articleOut({ title: 'Title after the restore' }),
  });

  async function saveRecovered(restore: () => unknown) {
    keep();
    const backend = articleBackend(undefined, { '/projects/p-1/articles/a-1/revisions/3/restore': restore });
    await openEditor();
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Discard' }));
    return backend;
  }

  it('restores the revision that was opened, on the etag the save gave, and builds the next save on the answer', async () => {
    const backend = await saveRecovered(restoreAnswer);

    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 5'));
    expect(backend.commands.filter((command) => command.path.endsWith('/restore'))).toEqual([
      expect.objectContaining({ method: 'POST', path: '/projects/p-1/articles/a-1/revisions/3/restore', body: { base_etag: 'etag-1', force: false } }),
    ]);
    expect(body()).toHaveTextContent('Overlap helps.');
    expect(body()).not.toHaveTextContent('Typed before the visit ended.');
    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Title after the restore' })).toBeInTheDocument();
    expect(copies()).toEqual([]);
    typeText('After. ');
    await pause();
    await waitFor(() => expect(saves(backend)).toHaveLength(2));
    expect(saves(backend)[1]?.body).toMatchObject({ base_etag: 'etag-2' });
  });

  it('shows the conflict, and leaves the editor as it is, when the article changed meanwhile', async () => {
    await saveRecovered(() => new Response(
      JSON.stringify({ detail: 'The article changed.', current_etag: 'etag-elsewhere', current_revision: revision(9) }),
      { status: 409, headers: { 'content-type': 'application/json' } },
    ));

    expect(await screen.findByText('This article was changed somewhere else.')).toBeInTheDocument();
    expect(body()).toHaveTextContent('Typed before the visit ended.');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });

  it('asks the server for nothing when none of the text was saved', async () => {
    keep();
    const backend = articleBackend(undefined, { '/projects/p-1/articles/a-1/revisions/3/restore': restoreAnswer });
    await openEditor();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

    await user.click(screen.getByRole('button', { name: 'Discard them' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Discard' }));

    expect(body()).toHaveTextContent('Overlap helps.');
    expect(backend.commands.filter((command) => command.path.endsWith('/restore'))).toEqual([]);
    expect(status()).toHaveTextContent('Saved, revision 3');
  });
});

describe('loading the newer version of the article over recovered text', () => {
  it('takes the notice about the recovered text away with it, and keeps the older versions', async () => {
    keep();
    plantBackup(USER, 'a-1', 'tab-b', { baseEtag: 'etag-old', document: article('Chunk overlap', 'Older.'), storedAt: '2026-02-01T09:00:00.000Z' });
    articleBackend(() => conflictAnswer());
    await openEditor();
    typeText('More. ');
    await pause();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(await screen.findByRole('button', { name: 'Load the newer version' }));

    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Discard and load' }));

    await waitFor(() => expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument());
    expect(screen.getByText('There is 1 unsaved version of this article in this browser.')).toBeInTheDocument();
  });
});
