import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/api/client';
import type { DocumentSave, SaveOutcome } from '@/api/projects';
import { article, revision } from '@/test/projects';

import { AUTOSAVE_DELAY_MS, RETRY_DELAYS_MS } from './documentSaver';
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

function setup() {
  const server = slowServer();
  const hook = renderHook(() => useDocumentSaving('p-1', OPENED, { send: server.send }));
  return { server, ...hook };
}

const pass = (ms: number) => act(async () => void vi.advanceTimersByTime(ms));

beforeEach(() => vi.useFakeTimers());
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
