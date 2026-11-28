import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/api/client';
import type { DocumentSave, OpenedDocument, SaveOutcome, StoredDocument } from '@/api/projects';
import { article, project, revision } from '@/test/projects';

import { AUTOSAVE_DELAY_MS, BACKUP_DELAY_MS, LEAVE_WAIT_MS, RETRY_DELAYS_MS } from './documentSaver';
import { readBackup, writeBackup } from './localBackup';
import { useDocumentSaving } from './useDocumentSaving';

const OPENED = { document: article('Title', 'opened'), etag: 'etag-0', revision: 3 };
const text = (value: string) => article('Title', value);

interface Request {
  save: DocumentSave;
  answer: (outcome: SaveOutcome) => Promise<void>;
  fail: (failure: unknown) => Promise<void>;
}

/** A server that answers when the test says so, and remembers what it was asked. */
function slowServer() {
  const requests: Request[] = [];
  let running = 0;
  let mostAtOnce = 0;
  const send = vi.fn(
    (_projectId: string, save: DocumentSave) =>
      new Promise<SaveOutcome>((resolve, reject) => {
        running += 1;
        mostAtOnce = Math.max(mostAtOnce, running);
        requests.push({
          save,
          answer: async (outcome) => {
            running -= 1;
            await act(async () => resolve(outcome));
          },
          fail: async (failure) => {
            running -= 1;
            await act(async () => reject(failure));
          },
        });
      }),
  );
  return { send, requests, mostAtOnce: () => mostAtOnce };
}

const saved = (etag: string, ordinal: number): SaveOutcome => ({
  status: 'saved',
  etag,
  revision: revision(ordinal),
  savedAt: '2026-03-01T10:05:00Z',
});

const conflict: SaveOutcome = {
  status: 'conflict',
  detail: 'This article was changed somewhere else.',
  currentEtag: 'etag-elsewhere',
  currentRevision: revision(9),
};

const unreachable = () => new ApiError(0, 'The server could not be reached.');

/** The article as the server has it now, for the check that follows a refused save. */
const servedAs = (document: StoredDocument, etag: string, ordinal: number): OpenedDocument => ({
  project: project({ id: 'p-1' }),
  document,
  etag,
  revision: revision(ordinal),
});

interface Setup {
  fetchCurrent?: (projectId: string) => Promise<OpenedDocument>;
  recovered?: StoredDocument;
}

function setup({ fetchCurrent = () => Promise.reject(unreachable()), recovered }: Setup = {}) {
  const server = slowServer();
  const current = vi.fn(fetchCurrent);
  const hook = renderHook(() => useDocumentSaving('p-1', OPENED, { send: server.send, fetchCurrent: current, recovered }));
  return { server, fetchCurrent: current, ...hook };
}

const pass = (ms: number) => act(async () => void vi.advanceTimersByTime(ms));

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
});
afterEach(() => vi.useRealTimers());

describe('autosaving', () => {
  it('starts saved, at the revision that was opened', () => {
    const { result } = setup();

    expect(result.current).toMatchObject({ status: 'saved', revision: 3, problem: null });
  });

  it('waits for a pause in typing, and each change restarts the wait', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    expect(result.current.status).toBe('unsaved');
    await pass(AUTOSAVE_DELAY_MS - 1);
    act(() => result.current.change(text('ab')));
    await pass(AUTOSAVE_DELAY_MS - 1);
    expect(server.send).not.toHaveBeenCalled();

    await pass(1);

    expect(server.send).toHaveBeenCalledTimes(1);
    expect(server.requests[0]?.save).toEqual({
      document: text('ab'),
      baseEtag: 'etag-0',
      checkpoint: false,
      force: false,
    });
    expect(result.current.status).toBe('saving');
  });

  it('is saved, at the revision the server answered with, once the request returns', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(saved('etag-1', 3));

    expect(result.current).toMatchObject({ status: 'saved', revision: 3 });
  });

  it('has no saved text until the server accepts one, and then the text it accepted', async () => {
    const { result, server } = setup();
    expect(result.current.savedDocument).toBeNull();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    expect(result.current.savedDocument).toBeNull();
    await server.requests[0]?.answer(saved('etag-1', 4));

    expect(result.current.savedDocument).toEqual(text('a'));
  });

  it('keeps one request in flight and sends the newest text, only, when it finishes', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    act(() => result.current.change(text('ab')));
    act(() => result.current.change(text('abc')));
    await pass(AUTOSAVE_DELAY_MS * 3);
    expect(server.send).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe('saving');

    await server.requests[0]?.answer(saved('etag-1', 4));

    expect(server.send).toHaveBeenCalledTimes(2);
    expect(server.requests[1]?.save.document).toEqual(text('abc'));
    expect(result.current.status).toBe('saving');
    await server.requests[1]?.answer(saved('etag-2', 4));
    expect(result.current.status).toBe('saved');
    expect(server.send).toHaveBeenCalledTimes(2);
    expect(server.mostAtOnce()).toBe(1);
  });

  it('bases each save on the etag the previous answer gave', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(saved('etag-1', 4));
    act(() => result.current.change(text('ab')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[1]?.answer(saved('etag-2', 4));
    act(() => result.current.change(text('abc')));
    await pass(AUTOSAVE_DELAY_MS);

    expect(server.requests.map((request) => request.save.baseEtag)).toEqual(['etag-0', 'etag-1', 'etag-2']);
  });

  it('shows the revision of the latest answer, which may repeat across autosaves', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(saved('etag-1', 4));
    act(() => result.current.change(text('ab')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[1]?.answer(saved('etag-2', 4));

    expect(result.current).toMatchObject({ status: 'saved', revision: 4 });
  });
});

describe('saving at once', () => {
  it('sends a checkpoint without waiting and drops the pending autosave', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    act(() => result.current.saveNow());
    await pass(AUTOSAVE_DELAY_MS * 2);

    expect(server.send).toHaveBeenCalledTimes(1);
    expect(server.requests[0]?.save).toMatchObject({ document: text('a'), checkpoint: true });
  });

  it('sends the checkpoint even when nothing changed since the last save', async () => {
    const { result, server } = setup();

    act(() => result.current.saveNow());

    expect(server.requests[0]?.save).toEqual({
      document: OPENED.document,
      baseEtag: 'etag-0',
      checkpoint: true,
      force: false,
    });
    await server.requests[0]?.answer(saved('etag-1', 4));
    expect(result.current.status).toBe('saved');
  });

  it('sends the checkpoint after a request already in flight, never beside it', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    act(() => result.current.saveNow());
    expect(server.send).toHaveBeenCalledTimes(1);

    await server.requests[0]?.answer(saved('etag-1', 4));

    expect(server.requests[1]?.save).toMatchObject({ baseEtag: 'etag-1', checkpoint: true });
    expect(server.mostAtOnce()).toBe(1);
  });
});

describe('when the server cannot be reached', () => {
  it.each([0, 502, 503, 504])('goes offline on status %i and keeps the text', async (status) => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(new ApiError(status, 'down'));

    expect(result.current.status).toBe('offline');
  });

  it('retries after 2, 5 and 10 seconds, then every 30', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);

    const waits = [...RETRY_DELAYS_MS, 30_000];
    for (const [attempt, wait] of waits.entries()) {
      await server.requests[attempt]?.fail(unreachable());
      expect(result.current.status).toBe('offline');
      await pass(wait - 1);
      expect(server.send).toHaveBeenCalledTimes(attempt + 1);
      await pass(1);
      expect(server.send).toHaveBeenCalledTimes(attempt + 2);
    }

    expect(waits).toEqual([2000, 5000, 10_000, 30_000, 30_000]);
    await server.requests[waits.length]?.answer(saved('etag-1', 4));
    expect(result.current.status).toBe('saved');
  });

  it('starts the backoff over after a save succeeds', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(unreachable());
    await pass(2000);
    await server.requests[1]?.fail(unreachable());
    await pass(5000);
    await server.requests[2]?.answer(saved('etag-1', 4));
    act(() => result.current.change(text('ab')));
    await pass(AUTOSAVE_DELAY_MS);

    await server.requests[3]?.fail(unreachable());
    await pass(2000);

    expect(server.send).toHaveBeenCalledTimes(5);
  });

  it('retries at once when the browser comes back online', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(unreachable());

    await act(async () => void window.dispatchEvent(new Event('online')));

    expect(server.send).toHaveBeenCalledTimes(2);
    expect(result.current.status).toBe('saving');
  });

  it('retries at once when the person asks', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(unreachable());

    act(() => result.current.retryNow());

    expect(server.send).toHaveBeenCalledTimes(2);
    await pass(30_000);
    expect(server.send).toHaveBeenCalledTimes(2);
  });

  it('sends the newest text on the retry, not the one that failed', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(unreachable());

    act(() => result.current.change(text('ab')));
    expect(result.current.status).toBe('offline');
    await pass(2000);

    expect(server.requests[1]?.save.document).toEqual(text('ab'));
  });

  it('does not treat the online event as a reason to save when nothing is waiting', async () => {
    const { server } = setup();

    await act(async () => void window.dispatchEvent(new Event('online')));

    expect(server.send).not.toHaveBeenCalled();
  });

  it('keeps a checkpoint that was asked for until it gets through', async () => {
    const { result, server } = setup();
    act(() => result.current.saveNow());
    await server.requests[0]?.fail(unreachable());

    await pass(2000);

    expect(server.requests[1]?.save.checkpoint).toBe(true);
  });
});

describe('when the article was changed elsewhere', () => {
  async function inConflict() {
    const context = setup();
    act(() => context.result.current.change(text('mine')));
    await pass(AUTOSAVE_DELAY_MS);
    await context.server.requests[0]?.answer(conflict);
    return context;
  }

  it('stops, and says which revision was saved elsewhere', async () => {
    const { result, server } = await inConflict();

    expect(result.current).toMatchObject({ status: 'conflict', conflictRevision: 9 });
    act(() => result.current.change(text('mine, more')));
    await pass(AUTOSAVE_DELAY_MS * 5);
    act(() => result.current.saveNow());

    expect(result.current.status).toBe('conflict');
    expect(server.send).toHaveBeenCalledTimes(1);
  });

  it('sends the newest text with force when the person keeps theirs', async () => {
    const { result, server } = await inConflict();
    act(() => result.current.change(text('mine, more')));

    act(() => result.current.keepMine());

    expect(server.requests[1]?.save).toEqual({
      document: text('mine, more'),
      baseEtag: 'etag-elsewhere',
      checkpoint: false,
      force: true,
    });
    await server.requests[1]?.answer(saved('etag-10', 10));
    expect(result.current).toMatchObject({ status: 'saved', revision: 10, conflictRevision: null });
  });

  it('is in conflict again if the article changed once more before it was overwritten', async () => {
    const { result, server } = await inConflict();

    act(() => result.current.keepMine());
    await server.requests[1]?.answer({ ...conflict, currentEtag: 'etag-again' });

    expect(result.current.status).toBe('conflict');
    act(() => result.current.keepMine());
    expect(server.requests[2]?.save).toMatchObject({ baseEtag: 'etag-again', force: true });
  });

  it('sends nothing once the newer copy was loaded, and builds on its etag', async () => {
    const { result, server } = await inConflict();

    act(() => result.current.adopt({ document: text('theirs'), etag: 'etag-elsewhere', revision: 9 }));

    expect(result.current).toMatchObject({ status: 'saved', revision: 9, conflictRevision: null });
    await pass(AUTOSAVE_DELAY_MS * 5);
    expect(server.send).toHaveBeenCalledTimes(1);
    act(() => result.current.change(text('theirs, then mine')));
    await pass(AUTOSAVE_DELAY_MS);
    expect(server.requests[1]?.save).toMatchObject({ baseEtag: 'etag-elsewhere', force: false });
  });

  it('ignores Keep mine when there is no conflict', async () => {
    const { result, server } = setup();

    act(() => result.current.keepMine());

    expect(server.send).not.toHaveBeenCalled();
  });
});

describe('when the server refuses the document', () => {
  it('says why, keeps the text, and does not try again by itself', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);

    await server.requests[0]?.fail(new ApiError(422, 'doc.content[2]: unknown node type.'));

    expect(result.current).toMatchObject({ status: 'invalid', problem: 'doc.content[2]: unknown node type.' });
    await pass(120_000);
    expect(server.send).toHaveBeenCalledTimes(1);
  });

  it('tries again with the next change', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(new ApiError(422, 'No.'));

    act(() => result.current.change(text('ab')));
    expect(result.current).toMatchObject({ status: 'unsaved', problem: null });
    await pass(AUTOSAVE_DELAY_MS);

    expect(server.requests[1]?.save.document).toEqual(text('ab'));
  });

  it('treats any other refusal as final for that text too', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);

    await server.requests[0]?.fail(new ApiError(404, 'No such project.'));

    expect(result.current).toMatchObject({ status: 'invalid', problem: 'No such project.' });
  });
});

describe('leaving the screen', () => {
  it('sends unsent text once, without waiting for the pause or for the answer', async () => {
    const { result, server, unmount } = setup();
    act(() => result.current.change(text('a')));

    unmount();

    expect(server.send).toHaveBeenCalledTimes(1);
    expect(server.requests[0]?.save.document).toEqual(text('a'));
    await pass(AUTOSAVE_DELAY_MS * 2);
    expect(server.send).toHaveBeenCalledTimes(1);
  });

  it('sends nothing when everything was saved', () => {
    const { server, unmount } = setup();

    unmount();

    expect(server.send).not.toHaveBeenCalled();
  });

  it('sends the text that was typed during a request after it, not beside it', async () => {
    const { result, server, unmount } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    act(() => result.current.change(text('ab')));

    unmount();
    expect(server.send).toHaveBeenCalledTimes(1);
    await server.requests[0]?.answer(saved('etag-1', 4));

    expect(server.requests[1]?.save).toMatchObject({ document: text('ab'), baseEtag: 'etag-1' });
  });

  it('tries unsent text once more when the save before had failed', async () => {
    const { result, server, unmount } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(unreachable());

    unmount();

    expect(server.send).toHaveBeenCalledTimes(2);
    await server.requests[1]?.fail(unreachable());
    await pass(60_000);
    expect(server.send).toHaveBeenCalledTimes(2);
  });

  it('does not send over a conflict', async () => {
    const { result, server, unmount } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(conflict);

    unmount();

    expect(server.send).toHaveBeenCalledTimes(1);
  });
});

describe('closing the tab', () => {
  const closing = () => {
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };

  it('asks the browser to confirm while there is unsent text', async () => {
    const { result } = setup();

    act(() => result.current.change(text('a')));
    expect(closing()).toBe(true);
    await pass(AUTOSAVE_DELAY_MS);
    expect(closing()).toBe(true);
  });

  it('asks while the text could not be sent, too', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);

    await server.requests[0]?.fail(unreachable());

    expect(closing()).toBe(true);
  });

  it('does not ask when everything is saved', async () => {
    const { result, server } = setup();
    expect(closing()).toBe(false);

    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(saved('etag-1', 4));

    expect(closing()).toBe(false);
  });

  it('stops asking once the screen is gone', () => {
    const { result, unmount } = setup();
    act(() => result.current.change(text('a')));

    unmount();

    expect(closing()).toBe(false);
  });
});

describe('the safety copy in this browser', () => {
  const stored = () => readBackup('p-1');

  it('is written 300 ms after the last change, with the newest text and the etag the next save builds on', () => {
    const { result } = setup();

    act(() => result.current.change(text('a')));
    act(() => void vi.advanceTimersByTime(BACKUP_DELAY_MS - 1));
    expect(stored()).toBeNull();
    act(() => void vi.advanceTimersByTime(1));

    expect(stored()).toMatchObject({ baseEtag: 'etag-0', document: text('a') });
  });

  it('waits again for each change, apart from the autosave', async () => {
    const { result, server } = setup();

    act(() => result.current.change(text('a')));
    await pass(200);
    act(() => result.current.change(text('ab')));
    await pass(200);
    expect(stored()).toBeNull();
    await pass(100);

    expect(stored()?.document).toEqual(text('ab'));
    expect(server.send).not.toHaveBeenCalled();
  });

  it('builds on the etag of the last save the server accepted', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(saved('etag-1', 4));

    act(() => result.current.change(text('ab')));
    await pass(BACKUP_DELAY_MS);

    expect(stored()).toMatchObject({ baseEtag: 'etag-1', document: text('ab') });
  });

  it.each([
    ['the server cannot be reached', (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(unreachable())],
    ['the session has ended', (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(new ApiError(401, 'Sign in.'))],
    ['the article was changed elsewhere', (server: ReturnType<typeof slowServer>) => server.requests[0]?.answer(conflict)],
    ['the server refuses the document', (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(new ApiError(422, 'No.'))],
    ['the server answers something else', (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(new ApiError(404, 'Gone.'))],
  ])('is written at once, without waiting, when %s', async (_name, refuse) => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    localStorage.clear();

    await refuse(server);

    expect(stored()).toMatchObject({ baseEtag: 'etag-0', document: text('a') });
  });

  it('is written at once when the screen is left, before the pause is over', () => {
    const { result, unmount } = setup();
    act(() => result.current.change(text('a')));

    unmount();

    expect(stored()).toMatchObject({ baseEtag: 'etag-0', document: text('a') });
  });

  it.each([
    ['changed elsewhere', async (server: ReturnType<typeof slowServer>) => server.requests[0]?.answer(conflict)],
    ['refused', async (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(new ApiError(422, 'No.'))],
  ])('is written when the screen is left while the article is %s, though nothing is sent', async (_name, refuse) => {
    const { result, server, unmount } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await refuse(server);
    localStorage.clear();

    unmount();

    expect(stored()).toMatchObject({ document: text('a') });
    expect(server.send).toHaveBeenCalledTimes(1);
  });

  it('is written at once when the page is hidden by closing, navigating away or switching tabs', () => {
    const { result } = setup();
    act(() => result.current.change(text('a')));

    window.dispatchEvent(new Event('pagehide'));
    expect(stored()?.document).toEqual(text('a'));
    localStorage.clear();

    act(() => result.current.change(text('ab')));
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    document.dispatchEvent(new Event('visibilitychange'));
    expect(stored()).toBeNull();
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    document.dispatchEvent(new Event('visibilitychange'));
    expect(stored()?.document).toEqual(text('ab'));
  });

  it('is not written for text that is saved', async () => {
    const { result, server, unmount } = setup();
    window.dispatchEvent(new Event('pagehide'));
    expect(stored()).toBeNull();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.answer(saved('etag-1', 4));

    window.dispatchEvent(new Event('pagehide'));
    unmount();

    expect(stored()).toBeNull();
  });

  it('is written while a save is in flight, because the request may never arrive', async () => {
    const { result } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    localStorage.clear();

    window.dispatchEvent(new Event('pagehide'));

    expect(stored()?.document).toEqual(text('a'));
  });

  it('is cleared once a save succeeds and nothing newer is waiting, and the pending write is dropped', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    act(() => result.current.saveNow());

    await server.requests[0]?.answer(saved('etag-1', 4));
    await pass(BACKUP_DELAY_MS * 3);

    expect(result.current.status).toBe('saved');
    expect(stored()).toBeNull();
  });

  it('is kept while newer text is waiting, and replaced by it', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    act(() => result.current.change(text('ab')));

    await server.requests[0]?.answer(saved('etag-1', 4));
    expect(stored()).not.toBeNull();
    await pass(BACKUP_DELAY_MS);
    expect(stored()).toMatchObject({ baseEtag: 'etag-1', document: text('ab') });
    await server.requests[1]?.answer(saved('etag-2', 4));

    expect(stored()).toBeNull();
  });

  it('is never cleared by leaving the screen, by an error, or by a failure to sign out', async () => {
    const { result, server, unmount } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await server.requests[0]?.fail(unreachable());

    unmount();
    await server.requests[1]?.fail(new ApiError(401, 'Sign in.'));

    expect(stored()).toMatchObject({ document: text('a') });
  });

  it('leaves a copy that was already there alone when leaving a screen with nothing unsaved', () => {
    writeBackup('p-1', { baseEtag: 'etag-0', document: text('kept') });
    const { unmount } = setup();

    unmount();

    expect(stored()?.document).toEqual(text('kept'));
  });

  it('is removed when the newer copy of the article replaces the text in the editor', async () => {
    const { result } = setup();
    act(() => result.current.change(text('a')));
    act(() => void vi.advanceTimersByTime(BACKUP_DELAY_MS));
    expect(stored()).not.toBeNull();

    act(() => result.current.adopt({ document: text('theirs'), etag: 'etag-9', revision: 9 }));

    expect(stored()).toBeNull();
  });

  it('is kept when the person clears a copy from an earlier visit while this tab still holds unsaved text', () => {
    const { result } = setup();
    act(() => result.current.change(text('a')));
    localStorage.clear();

    act(() => result.current.discardBackup());

    expect(stored()?.document).toEqual(text('a'));
  });

  it('is removed with an earlier copy when there is nothing unsaved in this tab', () => {
    writeBackup('p-1', { baseEtag: 'etag-old', document: text('old') });
    const { result } = setup();

    act(() => result.current.discardBackup());

    expect(stored()).toBeNull();
  });

  describe('when the browser cannot keep it', () => {
    const refuseStorage = () =>
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new DOMException('full', 'QuotaExceededError');
      });

    it('says so while the text is unsaved, and stops saying so once a copy can be kept again or the text is saved', async () => {
      const refusing = refuseStorage();
      const { result, server } = setup();
      expect(result.current.backupFailed).toBe(false);

      act(() => result.current.change(text('a')));
      act(() => void vi.advanceTimersByTime(BACKUP_DELAY_MS));
      expect(result.current).toMatchObject({ status: 'unsaved', backupFailed: true });

      refusing.mockRestore();
      act(() => result.current.change(text('ab')));
      act(() => void vi.advanceTimersByTime(BACKUP_DELAY_MS));
      expect(result.current.backupFailed).toBe(false);

      refuseStorage();
      act(() => result.current.change(text('abc')));
      act(() => void vi.advanceTimersByTime(BACKUP_DELAY_MS));
      expect(result.current.backupFailed).toBe(true);
      await pass(AUTOSAVE_DELAY_MS);
      await server.requests[0]?.answer(saved('etag-1', 4));
      expect(result.current).toMatchObject({ status: 'saved', backupFailed: false });
    });

    it('keeps saving as usual', async () => {
      refuseStorage();
      const { result, server } = setup();

      act(() => result.current.change(text('a')));
      await pass(AUTOSAVE_DELAY_MS);

      expect(server.requests[0]?.save.document).toEqual(text('a'));
    });
  });
});

describe('when the session has ended', () => {
  async function signedOut() {
    const context = setup();
    act(() => context.result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await context.server.requests[0]?.fail(new ApiError(401, 'Sign in.'));
    return context;
  }

  it('says so, and is not the same as a document the server refused', async () => {
    const { result } = await signedOut();

    expect(result.current).toMatchObject({ status: 'signed-out', problem: null });
  });

  it('stops saving, sets no retry, and keeps the newest text for the backup', async () => {
    const { result, server } = await signedOut();

    await pass(120_000);
    act(() => result.current.change(text('ab')));
    await pass(AUTOSAVE_DELAY_MS * 3);
    act(() => result.current.saveNow());
    act(() => result.current.retryNow());
    window.dispatchEvent(new Event('online'));

    expect(server.send).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe('signed-out');
    expect(readBackup('p-1')?.document).toEqual(text('ab'));
  });

  it('sends nothing more when the screen is left, and keeps the backup', async () => {
    const { result, server, unmount } = await signedOut();
    act(() => result.current.change(text('ab')));

    unmount();

    expect(server.send).toHaveBeenCalledTimes(1);
    expect(readBackup('p-1')?.document).toEqual(text('ab'));
  });
});

describe('leaving for another screen', () => {
  it('has nothing to wait for when everything is saved', async () => {
    const { result } = setup();

    await expect(result.current.saveBeforeLeaving()).resolves.toBeUndefined();
  });

  it('sends the unsent text at once and is done when it is saved', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    let done = false;

    act(() => void result.current.saveBeforeLeaving().then(() => (done = true)));
    await pass(0);
    expect(server.requests[0]?.save).toMatchObject({ document: text('a'), checkpoint: false });
    expect(done).toBe(false);
    await server.requests[0]?.answer(saved('etag-1', 4));

    expect(done).toBe(true);
  });

  it('waits for a save already in flight, and for the text typed since', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    act(() => result.current.change(text('ab')));
    let done = false;

    act(() => void result.current.saveBeforeLeaving().then(() => (done = true)));
    await server.requests[0]?.answer(saved('etag-1', 4));
    expect(done).toBe(false);
    await server.requests[1]?.answer(saved('etag-2', 4));

    expect(done).toBe(true);
    expect(server.mostAtOnce()).toBe(1);
  });

  it('is done, without a second try, when the save fails', async () => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    let done = false;

    act(() => void result.current.saveBeforeLeaving().then(() => (done = true)));
    await pass(0);
    await server.requests[0]?.fail(unreachable());

    expect(done).toBe(true);
    expect(server.send).toHaveBeenCalledTimes(1);
  });

  it('gives up after three seconds', async () => {
    const { result } = setup();
    act(() => result.current.change(text('a')));
    let done = false;

    act(() => void result.current.saveBeforeLeaving().then(() => (done = true)));
    await pass(LEAVE_WAIT_MS - 1);
    expect(done).toBe(false);
    await pass(1);

    expect(LEAVE_WAIT_MS).toBe(3000);
    expect(done).toBe(true);
  });

  it.each([
    ['changed elsewhere', async (server: ReturnType<typeof slowServer>) => server.requests[0]?.answer(conflict)],
    ['signed out', async (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(new ApiError(401, 'Sign in.'))],
    ['refused', async (server: ReturnType<typeof slowServer>) => server.requests[0]?.fail(new ApiError(422, 'No.'))],
  ])('does not wait when the article is %s', async (_name, refuse) => {
    const { result, server } = setup();
    act(() => result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await refuse(server);

    await expect(result.current.saveBeforeLeaving()).resolves.toBeUndefined();
    expect(server.send).toHaveBeenCalledTimes(1);
  });
});

describe('when only the answer to a save was lost', () => {
  const lost = async (context: ReturnType<typeof setup>) => {
    act(() => context.result.current.change(text('a')));
    await pass(AUTOSAVE_DELAY_MS);
    await context.server.requests[0]?.fail(unreachable());
  };

  it('is saved, on the etag the server holds, when the text it holds is what was sent', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('a'), 'etag-lost', 4) });
    await lost(context);
    const { result, server } = context;

    await pass(2000);
    await server.requests[1]?.answer(conflict);

    expect(result.current).toMatchObject({ status: 'saved', revision: 4, conflictRevision: null, savedDocument: text('a') });
    expect(server.send).toHaveBeenCalledTimes(2);
    await pass(120_000);
    expect(server.send).toHaveBeenCalledTimes(2);
    act(() => result.current.change(text('ab')));
    await pass(AUTOSAVE_DELAY_MS);
    expect(server.requests[2]?.save).toMatchObject({ baseEtag: 'etag-lost', document: text('ab') });
  });

  it('keeps no safety copy of text that is now known to be saved', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('a'), 'etag-lost', 4) });
    await lost(context);

    await pass(2000);
    await context.server.requests[1]?.answer(conflict);

    expect(readBackup('p-1')).toBeNull();
  });

  it('saves the text typed since on the etag the server holds, with no warning', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('a'), 'etag-lost', 4) });
    await lost(context);
    const { result, server } = context;
    act(() => result.current.change(text('ab')));

    await pass(2000);
    await server.requests[1]?.answer(conflict);

    expect(result.current.status).toBe('saving');
    expect(server.requests[2]?.save).toMatchObject({ baseEtag: 'etag-lost', document: text('ab'), force: false });
    await server.requests[2]?.answer(saved('etag-next', 5));
    expect(result.current).toMatchObject({ status: 'saved', revision: 5, conflictRevision: null });
    expect(server.mostAtOnce()).toBe(1);
  });

  it('recognises an earlier text that arrived, after later attempts failed too', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('a'), 'etag-lost', 4) });
    await lost(context);
    const { result, server } = context;
    act(() => result.current.change(text('ab')));
    await pass(2000);
    await server.requests[1]?.fail(unreachable());
    act(() => result.current.change(text('abc')));
    await pass(5000);

    await server.requests[2]?.answer(conflict);

    expect(server.requests[3]?.save).toMatchObject({ baseEtag: 'etag-lost', document: text('abc') });
    expect(result.current.status).toBe('saving');
  });

  it('is a conflict when the server holds something that was never sent from here', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('theirs'), 'etag-elsewhere', 9) });
    await lost(context);
    const { result, server } = context;

    await pass(2000);
    await server.requests[1]?.answer(conflict);

    expect(result.current).toMatchObject({ status: 'conflict', conflictRevision: 9 });
    await pass(AUTOSAVE_DELAY_MS * 3);
    expect(server.send).toHaveBeenCalledTimes(2);
    expect(readBackup('p-1')?.document).toEqual(text('a'));
  });

  it('asks the server only after a refusal as a conflict, and only once', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('a'), 'etag-lost', 4) });
    await lost(context);
    expect(context.fetchCurrent).not.toHaveBeenCalled();

    await pass(2000);
    await context.server.requests[1]?.answer(conflict);

    expect(context.fetchCurrent).toHaveBeenCalledTimes(1);
    expect(context.fetchCurrent).toHaveBeenCalledWith('p-1');
  });

  it('is a conflict when the check itself fails', async () => {
    const context = setup({ fetchCurrent: () => Promise.reject(unreachable()) });
    await lost(context);

    await pass(2000);
    await context.server.requests[1]?.answer(conflict);

    expect(context.result.current).toMatchObject({ status: 'conflict', conflictRevision: 9 });
  });

  it('keeps a checkpoint that was asked for, and sends it on the etag the server holds', async () => {
    const context = setup({ fetchCurrent: async () => servedAs(text('a'), 'etag-lost', 4) });
    act(() => context.result.current.change(text('a')));
    act(() => context.result.current.saveNow());
    await context.server.requests[0]?.fail(unreachable());
    await pass(2000);

    await context.server.requests[1]?.answer(conflict);

    expect(context.server.requests[2]?.save).toMatchObject({ baseEtag: 'etag-lost', checkpoint: true });
  });
});

describe('text that was brought back from this browser', () => {
  it('starts as unsaved and is saved by the ordinary autosave, on the etag it was written from', async () => {
    const { result, server } = setup({ recovered: text('brought back') });

    expect(result.current).toMatchObject({ status: 'unsaved', revision: 3 });
    await pass(AUTOSAVE_DELAY_MS - 1);
    expect(server.send).not.toHaveBeenCalled();
    await pass(1);

    expect(server.requests[0]?.save).toEqual({
      document: text('brought back'),
      baseEtag: 'etag-0',
      checkpoint: false,
      force: false,
    });
  });

  it('is saved as a version of its own, on top of the current one, when the person chooses it over a newer article', async () => {
    const { result, server } = setup();

    act(() => result.current.recover(text('mine')));
    expect(result.current.status).toBe('unsaved');
    await pass(AUTOSAVE_DELAY_MS);

    expect(server.requests[0]?.save).toEqual({
      document: text('mine'),
      baseEtag: 'etag-0',
      checkpoint: true,
      force: false,
    });
  });
});
