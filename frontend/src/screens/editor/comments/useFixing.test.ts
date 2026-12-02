import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, fakeEventSource, noConnection, noContent, refusal, type FakeBackend } from '@/test/backend';
import { fakeSaving } from '@/test/claims';
import { editProgress } from '@/test/comments';
import { ARTICLE } from '@/test/projects';

import { useFixing } from './useFixing';

afterEach(() => vi.unstubAllGlobals());

const FIX = '/projects/p-1/articles/a-1/comments/fix';
const STARTED = () => new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202 });

function mount(fix: () => unknown = STARTED, runningJobId: string | null = null) {
  const stream = fakeEventSource();
  const backend = fakeBackend({ [FIX]: (request: { method: string }) => (request.method === 'POST' ? fix() : noContent()) });
  const saving = fakeSaving();
  const refresh = vi.fn(() => Promise.resolve());
  const onNoConnection = vi.fn();
  const hook = renderHook(
    ({ jobId }: { jobId: string | null }) => useFixing({ article: ARTICLE, saving, runningJobId: jobId, refresh, refreshSoon: vi.fn(), onNoConnection }),
    { initialProps: { jobId: runningJobId } },
  );
  return { ...hook, stream, backend, saving, refresh, onNoConnection };
}

const posted = (backend: FakeBackend) => backend.commands.filter((command) => command.method === 'POST');

describe('starting a run', () => {
  it('sends the article first, then asks for edits, and follows the job it is given', async () => {
    const { result, backend, saving, stream } = mount();

    await act(() => result.current.start(['m-1']));

    expect(saving.saveBeforeLeaving).toHaveBeenCalled();
    expect(posted(backend)[0]?.body).toEqual({ comment_ids: ['m-1'] });
    expect(result.current.running).toBe(true);
    expect(stream.url()).toMatch(/\/jobs\/job-1\/events$/);
  });

  it('starts only one run at a time', async () => {
    const { result, backend } = mount();
    await act(() => result.current.start(null));

    await act(() => result.current.start(null));

    expect(posted(backend)).toHaveLength(1);
  });

  it('says there is no model connection to whoever must show it', async () => {
    const { result, onNoConnection } = mount(() => noConnection());

    await act(() => result.current.start(null));

    expect(onNoConnection).toHaveBeenCalled();
    expect(result.current.running).toBe(false);
  });

  it('keeps the sentence for edits that are being written already, and reads the list to find them', async () => {
    const { result, refresh } = mount(() => refusal(409, 'Edits are still being written. Wait for them or stop them.'));

    await act(() => result.current.start(null));

    expect(result.current.notice).toBe('Edits are still being written. Wait for them or stop them.');
    expect(refresh).toHaveBeenCalled();
  });

  it('keeps the sentence for nothing to fix', async () => {
    const { result } = mount(() => refusal(422, 'There are no pending comments.'));

    await act(() => result.current.start(null));

    expect(result.current.notice).toBe('There are no pending comments.');
  });

  it('keeps for how long to wait', async () => {
    const { result } = mount(() => refusal(429, 'Too many.', { 'Retry-After': '20' }));
    const before = Date.now();

    await act(() => result.current.start(null));

    expect(result.current.waitUntil).toBeGreaterThanOrEqual(before + 20_000);
  });

  it('says it could not start when the request itself failed', async () => {
    const { result } = mount(() => refusal(500, 'Broken.'));

    await act(() => result.current.start(null));

    expect(result.current.error).toBe('Broken.');
  });

  it('forgets the last sentences when it starts again', async () => {
    let answer: () => unknown = () => refusal(422, 'There are no pending comments.');
    const { result } = mount(() => answer());
    await act(() => result.current.start(null));
    answer = STARTED;

    await act(() => result.current.start(null));

    expect(result.current.notice).toBeNull();
  });
});

describe('a run that is going', () => {
  it('is followed when the list says one is, as is one that began before the page was opened', async () => {
    const { stream } = mount(STARTED, 'job-9');

    await waitFor(() => expect(stream.url()).toMatch(/\/jobs\/job-9\/events$/));
  });

  it('shows its progress, and is finished when the job ends', async () => {
    const { result, stream, refresh } = mount(STARTED, 'job-9');
    await waitFor(() => expect(result.current.running).toBe(true));

    act(() => stream.emit(editProgress(1, 2)));
    expect(result.current.progress).toEqual({ done: 1, total: 2 });
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));

    expect(result.current.running).toBe(false);
    expect(result.current.finished).toBe(true);
    expect(refresh).toHaveBeenCalled();
  });

  it('is not followed a second time when the list still names the job that ended', async () => {
    const { result, stream, rerender } = mount(STARTED, 'job-9');
    await waitFor(() => expect(result.current.running).toBe(true));
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));

    rerender({ jobId: 'job-9' });

    expect(result.current.running).toBe(false);
  });

  it('is stopped on request, and says so while the request is out and until the job ends', async () => {
    const { result, backend, stream } = mount(STARTED, 'job-9');
    await waitFor(() => expect(result.current.running).toBe(true));

    await act(() => result.current.stop());

    expect(backend.commands.some((command) => command.method === 'DELETE' && command.path === FIX)).toBe(true);
    expect(result.current.stopping).toBe(true);
    act(() => stream.emit({ event: 'job.status', data: { status: 'cancelled', terminal: true } }));
    expect(result.current.stopping).toBe(false);
  });

  it('says why it could not be stopped', async () => {
    const { result } = mount(STARTED, 'job-9');
    await waitFor(() => expect(result.current.running).toBe(true));
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(refusal(500, 'Broken.'))));

    await act(() => result.current.stop());

    expect(result.current.error).toBe('Broken.');
    expect(result.current.stopping).toBe(false);
  });
});
