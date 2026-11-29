import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Source } from '@/api/sources';
import { fakeBackend, fakeEventSource, noContent, refusal, type RecordedRequest, type SentFile } from '@/test/backend';
import { created, detailOf, heldUploads, readingSource, source } from '@/test/sources';

import { POLL_MS } from './useJobFollowing';
import { useProjectSources } from './useProjectSources';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const file = (name: string, content = 'text') => new File([content], name);
const sentName = (request: RecordedRequest) => (request.body as { file: SentFile }).file.name;

const NOTES = source({ id: 's-1', name: 'eval-run-notes.md' });
const RESULTS = source({ id: 's-2', name: 'retrieval-results.csv' });

/** A server that stores whatever is uploaded as a source named after the file, and answers when the test lets it. */
function uploadServer(extra: Record<string, unknown> = {}) {
  const uploads = heldUploads();
  const backend = fakeBackend({ '/projects/p-1/sources': uploads.route, ...extra });
  return { backend, held: uploads.held, accept: uploads.accept, refuse: uploads.refuse };
}

const uploads = (backend: { commands: RecordedRequest[] }) =>
  backend.commands.filter((command) => command.path === '/projects/p-1/sources').map(sentName);

async function loaded(list: Source[] = [NOTES, RESULTS]) {
  const hook = renderHook(() => useProjectSources('p-1'));
  await waitFor(() => expect(hook.result.current.loading).toBe(false));
  expect(hook.result.current.sources).toEqual(list);
  return hook;
}

describe('loading', () => {
  it('loads the list of sources, oldest first', async () => {
    fakeBackend({ '/projects/p-1/sources': [NOTES, RESULTS] });

    const { result } = renderHook(() => useProjectSources('p-1'));
    expect(result.current.loading).toBe(true);

    await waitFor(() => expect(result.current.sources).toEqual([NOTES, RESULTS]));
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it('says why the list could not be loaded, and loads it again on request', async () => {
    let up = false;
    fakeBackend({ '/projects/p-1/sources': () => (up ? [NOTES] : refusal(404, 'No such project.')) });

    const { result } = renderHook(() => useProjectSources('p-1'));
    await waitFor(() => expect(result.current.error).toBe('No such project.'));

    up = true;
    act(() => result.current.reload());
    await waitFor(() => expect(result.current.sources).toEqual([NOTES]));
    expect(result.current.error).toBeNull();
  });
});

describe('adding files', () => {
  it('shows each file in the list at once, before the server answers', async () => {
    uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('eval-run-notes.md', 'abc'), file('retrieval-results.csv')]));

    expect(result.current.uploads.map(({ name, size, error }) => ({ name, size, error }))).toEqual([
      { name: 'eval-run-notes.md', size: 3, error: null },
      { name: 'retrieval-results.csv', size: 4, error: null },
    ]);
  });

  it('uploads the files one at a time, in the order they were given', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('a.md'), file('b.md'), file('c.md')]));
    await waitFor(() => expect(server.held).toHaveLength(1));
    expect(uploads(server.backend)).toEqual(['a.md']);

    await server.accept(0);
    await waitFor(() => expect(server.held).toHaveLength(2));
    expect(uploads(server.backend)).toEqual(['a.md', 'b.md']);

    await server.accept(1);
    await waitFor(() => expect(server.held).toHaveLength(3));
    await server.accept(2);
    expect(uploads(server.backend)).toEqual(['a.md', 'b.md', 'c.md']);
  });

  it('replaces the local entry with the server\'s source when it answers', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('a.md')]));
    await waitFor(() => expect(server.held).toHaveLength(1));
    await server.accept(0);

    expect(result.current.uploads).toEqual([]);
    expect(result.current.sources.map((entry) => entry.name)).toEqual(['a.md']);
  });

  it('sends the files with the role it was given', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('old-draft.docx')], 'draft'));
    await waitFor(() => expect(server.held).toHaveLength(1));

    expect(server.backend.commands[0]?.body).toMatchObject({ role: 'draft' });
  });

  it('keeps a refused file with the server\'s sentence and goes on with the rest', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('too-big.pdf'), file('notes.md')]));
    await waitFor(() => expect(server.held).toHaveLength(1));
    await server.refuse(0, 413, 'Files up to 25 MB can be added.');
    await waitFor(() => expect(server.held).toHaveLength(2));
    await server.accept(1);

    expect(result.current.uploads).toMatchObject([{ name: 'too-big.pdf', error: 'Files up to 25 MB can be added.' }]);
    expect(result.current.sources.map((entry) => entry.name)).toEqual(['notes.md']);
  });

  it('goes on after a project that is full refuses a file', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('a.md'), file('b.md')]));
    await waitFor(() => expect(server.held).toHaveLength(1));
    await server.refuse(0, 409, 'A project holds at most 200 sources.');
    await waitFor(() => expect(server.held).toHaveLength(2));

    expect(result.current.uploads[0]?.error).toBe('A project holds at most 200 sources.');
  });

  it('sends a refused file again on request, and drops it on request', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('a.md'), file('b.md')]));
    await waitFor(() => expect(server.held).toHaveLength(1));
    await server.refuse(0, 413, 'Files up to 25 MB can be added.');
    await waitFor(() => expect(server.held).toHaveLength(2));
    await server.refuse(1, 413, 'Files up to 25 MB can be added.');

    const [first, second] = result.current.uploads;
    act(() => result.current.tryAgain(first?.id ?? ''));
    expect(result.current.uploads[0]?.error).toBeNull();
    await waitFor(() => expect(server.held).toHaveLength(3));
    await server.accept(2);
    act(() => result.current.dismiss(second?.id ?? ''));

    expect(result.current.uploads).toEqual([]);
    expect(result.current.sources.map((entry) => entry.name)).toEqual(['a.md']);
  });

  it('counts the files of a drop that were added, for the line that reports them', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('a.md'), file('b.md')]));
    expect(result.current.batch).toEqual({ total: 2, added: 0 });
    await waitFor(() => expect(server.held).toHaveLength(1));
    await server.accept(0);
    await waitFor(() => expect(server.held).toHaveLength(2));
    await server.accept(1);

    expect(result.current.batch).toEqual({ total: 2, added: 2 });
  });

  it('starts a new count for a drop after the earlier one is over', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([file('a.md')]));
    await waitFor(() => expect(server.held).toHaveLength(1));
    await server.accept(0);
    act(() => result.current.add([file('b.md')]));

    expect(result.current.batch).toEqual({ total: 1, added: 0 });
  });

  it('adds nothing for an empty drop', async () => {
    const server = uploadServer();
    const { result } = await loaded([]);

    act(() => result.current.add([]));

    expect(result.current.uploads).toEqual([]);
    expect(server.held).toEqual([]);
  });
});

describe('changing a source', () => {
  it('adds pasted text as a source', async () => {
    const backend = fakeBackend({
      '/projects/p-1/sources': [],
      '/projects/p-1/sources/text': () => created(source({ id: 's-9', name: 'Pasted notes' })),
    });
    const { result } = await loaded([]);

    await act(() => result.current.paste('Pasted notes', 'Four tests failed.'));

    expect(result.current.sources.map((entry) => entry.name)).toEqual(['Pasted notes']);
    expect(backend.commands[0]?.body).toMatchObject({ name: 'Pasted notes', text: 'Four tests failed.' });
  });

  it('throws the server\'s refusal of pasted text, for the dialog to show', async () => {
    fakeBackend({
      '/projects/p-1/sources': [],
      '/projects/p-1/sources/text': () => refusal(422, 'The text is empty.'),
    });
    const { result } = await loaded([]);

    await expect(result.current.paste('Pasted notes', '')).rejects.toMatchObject({ status: 422 });
  });

  it('renames, changes the role of, replaces and retries a source in the list', async () => {
    let stored = NOTES;
    fakeBackend({
      '/projects/p-1/sources': [NOTES, RESULTS],
      '/projects/p-1/sources/s-1': (request: RecordedRequest) => (stored = { ...stored, ...(request.body as Partial<Source>) }),
      '/projects/p-1/sources/s-1/revisions': () =>
        created({ ...NOTES, revision: { ...NOTES.revision, ordinal: 2 } }),
      '/projects/p-1/sources/s-1/retry': () => ({ ...NOTES, revision: { ...NOTES.revision, ordinal: 2, segment_count: 9 } }),
    });
    const { result } = await loaded();

    await act(() => result.current.rename('s-1', 'notes.md'));
    expect(result.current.sources[0]?.name).toBe('notes.md');

    await act(() => result.current.setRole('s-1', 'draft'));
    expect(result.current.sources[0]).toMatchObject({ name: 'notes.md', role: 'draft' });

    await act(() => result.current.replace('s-1', file('eval-run-notes.md')));
    expect(result.current.sources[0]?.revision.ordinal).toBe(2);

    await act(() => result.current.retry('s-1'));
    expect(result.current.sources[0]?.revision.segment_count).toBe(9);
    expect(result.current.sources[1]).toEqual(RESULTS);
  });

  it('removes a source from the list once the server has deleted it', async () => {
    fakeBackend({
      '/projects/p-1/sources': [NOTES, RESULTS],
      '/projects/p-1/sources/s-1': () => noContent(),
    });
    const { result } = await loaded();

    await act(() => result.current.remove('s-1'));

    expect(result.current.sources).toEqual([RESULTS]);
  });

  it('keeps the source when the server refuses to delete it', async () => {
    fakeBackend({
      '/projects/p-1/sources': [NOTES],
      '/projects/p-1/sources/s-1': () => refusal(404, 'No such source.'),
    });
    const { result } = await loaded([NOTES]);

    await expect(result.current.remove('s-1')).rejects.toMatchObject({ status: 404 });
    expect(result.current.sources).toEqual([NOTES]);
  });
});

describe('sources that are being read', () => {
  const READING = readingSource('s-3', 'design-doc-v3.pdf', 'job-3');
  const READ = source({ id: 's-3', name: 'design-doc-v3.pdf' });

  it('fetches that one source again when its job ends, and stops listening', async () => {
    const stream = fakeEventSource();
    const backend = fakeBackend({
      '/projects/p-1/sources': [NOTES, READING],
      '/projects/p-1/sources/s-3': detailOf(READ),
    });
    const { result } = await loaded([NOTES, READING]);
    expect(stream.url()).toMatch(/\/jobs\/job-3\/events$/);

    act(() => stream.emit({ event: 'job.status', data: { status: 'running', terminal: false } }));
    expect(backend.requests.filter((request) => request.path === '/projects/p-1/sources/s-3')).toHaveLength(0);

    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));

    await waitFor(() => expect(result.current.sources[1]?.revision.status).toBe('ready'));
    expect(result.current.sources[0]).toEqual(NOTES);
    expect(stream.closed()).toBe(true);
  });

  it('fetches the source when the extraction is announced, without waiting for the end of the stream', async () => {
    const stream = fakeEventSource();
    fakeBackend({ '/projects/p-1/sources': [READING], '/projects/p-1/sources/s-3': detailOf(READ) });
    const { result } = await loaded([READING]);

    act(() => stream.emit({ event: 'source.extracted', data: { payload: { status: 'ready' } } }));

    await waitFor(() => expect(result.current.sources[0]?.revision.status).toBe('ready'));
  });

  it('follows the job of a file that was just added', async () => {
    const stream = fakeEventSource();
    fakeBackend({
      '/projects/p-1/sources': (request: RecordedRequest) => (request.method === 'GET' ? [] : created(READING)),
      '/projects/p-1/sources/s-3': detailOf(READ),
    });
    const { result } = await loaded([]);

    act(() => result.current.add([file('design-doc-v3.pdf')]));
    await waitFor(() => expect(stream.url()).toMatch(/job-3/));
    act(() => stream.emit({ event: 'job.status', data: { terminal: true } }));

    await waitFor(() => expect(result.current.sources[0]?.revision.status).toBe('ready'));
  });

  it('reads the list every five seconds while something is being read, and stops when nothing is', async () => {
    fakeEventSource();
    let reads = 0;
    fakeBackend({
      '/projects/p-1/sources': () => {
        reads += 1;
        return reads < 3 ? [READING] : [READ];
      },
    });
    const { result } = renderHook(() => useProjectSources('p-1'));
    await waitFor(() => expect(result.current.sources).toEqual([READING]));
    expect(reads).toBe(1);

    await act(() => vi.advanceTimersByTimeAsync(POLL_MS - 100));
    expect(reads).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(reads).toBe(2);
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
    expect(reads).toBe(3);
    expect(result.current.sources).toEqual([READ]);

    await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 3));
    expect(reads).toBe(3);
  });

  it('does not poll when nothing is being read', async () => {
    let reads = 0;
    fakeBackend({
      '/projects/p-1/sources': () => {
        reads += 1;
        return [NOTES];
      },
    });
    await loaded([NOTES]);

    await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 3));

    expect(reads).toBe(1);
  });

  it('keeps the list when a background read fails', async () => {
    fakeEventSource();
    let reads = 0;
    fakeBackend({
      '/projects/p-1/sources': () => {
        reads += 1;
        return reads === 1 ? [READING] : refusal(500, 'Internal Server Error');
      },
    });
    const { result } = renderHook(() => useProjectSources('p-1'));
    await waitFor(() => expect(result.current.sources).toEqual([READING]));

    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));

    expect(reads).toBe(2);
    expect(result.current.sources).toEqual([READING]);
    expect(result.current.error).toBeNull();
  });

  it('closes the streams and clears the timer when the screen goes', async () => {
    const stream = fakeEventSource();
    let reads = 0;
    fakeBackend({
      '/projects/p-1/sources': () => {
        reads += 1;
        return [READING];
      },
    });
    const { result, unmount } = renderHook(() => useProjectSources('p-1'));
    await waitFor(() => expect(result.current.sources).toEqual([READING]));

    unmount();
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 3));

    expect(stream.closed()).toBe(true);
    expect(reads).toBe(1);
  });
});
