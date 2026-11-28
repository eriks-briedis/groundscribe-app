/**
 * Text that was typed and never saved must come back: whatever ended the visit
 * (a session, a connection, a closed tab), the next visit starts from it.
 */
import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SESSION_CHANNEL } from '@/app/sessionChannel';
import { navigate } from '@/app/router';
import { WRITER, address, backendFor } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { OPENED, articleBackend, openEditor, pause, savedAs, saves, status, typeText } from '@/test/editorScreen';
import { article } from '@/test/projects';

import { AUTOSAVE_DELAY_MS, BACKUP_DELAY_MS } from './documentSaver';
import { readBackup, writeBackup } from './localBackup';

const BROUGHT_BACK = 'Changes that had not been saved were brought back from this browser.';
const KEPT = article('Chunk overlap', 'Typed before the visit ended.');

const keep = (baseEtag = 'etag-0') => writeBackup('p-1', { baseEtag, document: KEPT });
const body = () => screen.getByRole('textbox', { name: 'Article' });
const goTo = (path: string) => act(() => navigate(path));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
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
    writeBackup('p-1', { baseEtag: 'etag-old', document: OPENED.document });
    articleBackend();
    await openEditor();

    expect(screen.queryByText(BROUGHT_BACK)).not.toBeInTheDocument();
    expect(readBackup('p-1')).toBeNull();
  });

  it('opens as usual when the browser has no storage at all', async () => {
    vi.stubGlobal('localStorage', undefined);
    articleBackend();
    await openEditor();

    expect(status()).toHaveTextContent('Saved, revision 3');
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
    expect(readBackup('p-1')).toBeNull();
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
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
    expect(readBackup('p-1')).toBeNull();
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
    expect(readBackup('p-1')).not.toBeNull();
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
    expect(readBackup('p-1')?.document).toEqual(KEPT);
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
    expect(readBackup('p-1')).toBeNull();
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
    expect(readBackup('p-1')).toBeNull();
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
    expect(readBackup('p-1')).toBeNull();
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

    expect(body()).toHaveTextContent('Newer. ');
    expect(readBackup('p-1')?.document).toMatchObject({ type: 'doc' });
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain('Newer. ');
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
    expect(readBackup('p-1')).toMatchObject({ baseEtag: 'etag-0' });
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain('Notes. ');
    await pause(AUTOSAVE_DELAY_MS);
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(readBackup('p-1')).toBeNull();
  });

  it('stays while the server cannot be reached', async () => {
    articleBackend(() => refusal(503, 'busy'));
    await openEditor();

    typeText('Notes. ');
    await pause();

    expect(status()).toHaveTextContent('Not saved. Retrying…');
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain('Notes. ');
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
      '/projects/p-1/document': (request: RecordedRequest) => {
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
    expect(address()).toBe('/sign-in?next=%2Fprojects%2Fp-1%2Feditor');
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain(typed);
    await signInAgain();

    await screen.findByRole('textbox', { name: 'Article' });
    expect(address()).toBe('/projects/p-1/editor');
    expect(body()).toHaveTextContent(typed);
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
    expect(status()).toHaveTextContent('Unsaved changes');
    const before = saves(backend).length;
    await pause();
    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 4'));

    expect(saves(backend)).toHaveLength(before + 1);
    expect(JSON.stringify(saves(backend).at(-1)?.body)).toContain(typed);
    expect(saves(backend).at(-1)?.body).toMatchObject({ base_etag: 'etag-0' });
    expect(readBackup('p-1')).toBeNull();
  });

  it('is told by another tab that signed out, and still comes back after signing in', async () => {
    lapsingBackend();
    await openEditor();
    typeText('Notes on ');
    const other = new BroadcastChannel(SESSION_CHANNEL);

    other.postMessage('signed-out');
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    other.close();
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain(typed);
    await signInAgain();
    // Signing out elsewhere is not a lapse, so sign-in does not lead back by itself.
    await screen.findByRole('heading', { name: 'Projects' });
    goTo('/projects/p-1/editor');

    await screen.findByRole('textbox', { name: 'Article' });
    expect(body()).toHaveTextContent(typed);
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });

  it('is kept when the writer leaves the editor with the server out of reach and then signs out', async () => {
    const state = { up: false };
    backendFor(WRITER, {
      '/projects/p-1/document': (request: RecordedRequest) => {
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
    goTo('/projects/p-1/editor');

    await screen.findByRole('textbox', { name: 'Article' });
    expect(body()).toHaveTextContent(typed);
    expect(screen.getByText(BROUGHT_BACK)).toBeInTheDocument();
  });
});

describe('leaving the editor for another screen', () => {
  it.each([
    ['Versions', '/projects/p-1/versions'],
    ['Export', '/projects/p-1/export'],
  ])('lets the text reach the server before %s opens, and shows that it is waiting', async (name, path) => {
    let answer: (response: unknown) => void = () => undefined;
    const backend = articleBackend(() => new Promise((resolve) => (answer = resolve)), {
      '/projects/p-1/revisions': [],
    });
    await openEditor();
    typeText('Notes. ');

    await userEvent.click(screen.getByRole('link', { name }));

    expect(screen.getByRole('link', { name: 'Saving…' })).toHaveAttribute('aria-busy', 'true');
    expect(address()).toBe('/projects/p-1/editor');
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

    await waitFor(() => expect(address()).toBe('/projects/p-1/export'));
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain('Notes. ');
  });

  it('opens the screen after three seconds when the server does not answer', async () => {
    articleBackend(() => new Promise(() => undefined));
    await openEditor();
    typeText('Notes. ');

    await userEvent.click(screen.getByRole('link', { name: 'Versions' }));
    await pause(2900);
    expect(address()).toBe('/projects/p-1/editor');
    await pause(200);

    await waitFor(() => expect(address()).toBe('/projects/p-1/versions'));
    expect(JSON.stringify(readBackup('p-1')?.document)).toContain('Notes. ');
  });

  it('does not wait, or change the link, when everything is saved', async () => {
    const backend = articleBackend();
    await openEditor();

    await userEvent.click(screen.getByRole('link', { name: 'Versions' }));

    expect(address()).toBe('/projects/p-1/versions');
    expect(saves(backend)).toHaveLength(0);
  });
});
