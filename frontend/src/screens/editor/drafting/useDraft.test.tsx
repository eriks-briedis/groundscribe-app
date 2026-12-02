import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { DraftState } from '@/api/draft';
import type { EditorHandle, DocumentJSON } from '@/editor';
import { doc, paragraph, text } from '@/editor/testing';
import { fakeBackend, fakeEventSource, noContent, refusal, type FakeBackend, type FakeStream, type RecordedRequest } from '@/test/backend';
import { claimsState, fakeSaving } from '@/test/claims';
import { DRAFT_MARKDOWN, NO_DRAFT, delta, done, draftState, ended, failedDraft, finishedDraft } from '@/test/draft';
import { ARTICLE } from '@/test/projects';

import { handledDraft, rememberHandledDraft } from './handledDraft';
import { OFFER_WINDOW_MS, useDraft } from './useDraft';
import { PREVIEW_REFRESH_MS } from '../useStreamedText';

const NOW = new Date('2026-03-01T12:00:00Z');
const RECENTLY = '2026-03-01T11:00:00Z';
const EMPTY_PAGE = doc(paragraph('b1'));
const WRITTEN = doc(paragraph('b1', text('My own sentence.')));
const KEY = 'groundscribe:draft-handled:a-1';

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

interface Setup {
  state?: DraftState;
  article?: DocumentJSON;
  claims?: Parameters<typeof claimsState>[1];
  cancel?: (request: RecordedRequest) => unknown;
}

/** The hook over a server and an editor the test can look into; `stream` is the draft job's. */
function mount({ state = NO_DRAFT, article = EMPTY_PAGE, claims = {}, cancel = () => noContent() }: Setup = {}) {
  const stream = fakeEventSource();
  const server = { state, cancel };
  const backend: FakeBackend = fakeBackend({
    '/projects/p-1/articles/a-1/draft': (request: RecordedRequest) => (request.method === 'GET' ? server.state : server.cancel(request)),
  });
  const calls: string[] = [];
  const handle = {
    getDocument: vi.fn(() => article),
    setDocument: vi.fn(() => void calls.push('replace')),
    appendDocument: vi.fn(() => void calls.push('append')),
    focus: vi.fn(),
  };
  const saving = fakeSaving({ saveNow: vi.fn(() => void calls.push('checkpoint')) });
  const claimState = claimsState([], { checkNow: vi.fn(() => Promise.resolve()), ...claims });
  const hook = renderHook(() => useDraft(ARTICLE, { editor: { current: handle as unknown as EditorHandle }, saving, claims: claimState }));
  return { ...hook, stream, backend, handle, saving, claims: claimState, calls, server };
}

const emit = (stream: FakeStream, ...frames: Parameters<FakeStream['emit']>[0][]) => act(() => frames.forEach((frame) => stream.emit(frame)));
const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const deletes = (backend: FakeBackend) => backend.commands.filter((command) => command.method === 'DELETE');

describe('a draft that is being written', () => {
  it('is followed on its stream from the moment the editor opens', async () => {
    const { result, stream } = mount({ state: draftState({ running_job_id: 'job-1' }) });

    await waitFor(() => expect(result.current.running).toBe(true));
    expect(stream.url()).toMatch(/\/jobs\/job-1\/events$/);
  });

  it('shows the words and the text that have arrived, with its line breaks', async () => {
    const { result, stream } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, delta('# Notes on a failed'), delta(' retrieval eval\n\nThe pass rate'));
    expect(result.current.text).toBe('');
    await advance(PREVIEW_REFRESH_MS);

    expect(result.current.text).toBe('# Notes on a failed retrieval eval\n\nThe pass rate');
    expect(result.current.words).toBe(10);
    expect(result.current.showing).toBe(true);
  });

  it('leaves the article alone while it is written', async () => {
    const { result, stream, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, delta('Some text.'));
    await advance(PREVIEW_REFRESH_MS);

    expect(handle.setDocument).not.toHaveBeenCalled();
    expect(handle.appendDocument).not.toHaveBeenCalled();
  });

  it('is stopped on request: the server is told, the panel closes and nothing is inserted', async () => {
    const { result, stream, backend, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));
    await emit(stream, delta('Some text.'));

    await act(() => result.current.stop());
    await emit(stream, done(), ended('succeeded'));

    expect(deletes(backend)).toHaveLength(1);
    expect(result.current.running).toBe(false);
    expect(result.current.showing).toBe(false);
    expect(stream.closed()).toBe(true);
    expect(handle.setDocument).not.toHaveBeenCalled();
  });

  it('says so when it could not be stopped, and goes on', async () => {
    const { result, stream } = mount({ state: draftState({ running_job_id: 'job-1' }), cancel: () => refusal(500, 'The server broke.') });
    await waitFor(() => expect(result.current.running).toBe(true));

    await act(() => result.current.stop());

    expect(result.current.problem).toBe('The server broke.');
    expect(result.current.running).toBe(true);
    expect(stream.closed()).toBe(false);
  });

  it('is let go of, with its timers, when the editor closes', async () => {
    const { result, stream, unmount } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));
    await emit(stream, delta('Some text.'));

    unmount();

    expect(stream.closed()).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe('a draft that is done, in an empty article', () => {
  it('keeps a pipe table in a draft as visible text, since models do not write tables', async () => {
    const { result, stream, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, done({ markdown: '# Results\n\n| Suite | Passed |\n| --- | --- |\n| v2 | 6 of 10 |\n' }), ended('succeeded'));

    await waitFor(() => expect(handle.setDocument).toHaveBeenCalledTimes(1));
    const [inserted] = handle.setDocument.mock.calls[0] as unknown as [DocumentJSON];
    expect(inserted.content.map((node) => node.type)).toEqual(['heading', 'paragraph']);
    expect(JSON.stringify(inserted)).toContain('| Suite | Passed | | --- | --- | | v2 | 6 of 10 |');
  });

  it('goes in as the whole article in one undoable step, is saved as a kept version, and says so', async () => {
    const { result, stream, handle, saving, calls } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, done({ words: 42 }), ended('succeeded'));

    await waitFor(() => expect(result.current.notice).toEqual({ kind: 'placed', how: 'empty', words: 42, jobId: 'job-1' }));
    expect(handle.setDocument).toHaveBeenCalledTimes(1);
    const [inserted, options] = handle.setDocument.mock.calls[0] as unknown as [DocumentJSON, { history: string }];
    expect(options).toEqual({ history: 'undoable' });
    expect(inserted.content[0]).toMatchObject({ type: 'heading', content: [{ type: 'text', text: 'Notes on a failed retrieval eval' }] });
    expect(JSON.stringify(inserted)).toContain('[TODO: add the number of multi-hop questions]');
    expect(calls).toEqual(['replace', 'checkpoint']);
    expect(saving.saveBeforeLeaving).toHaveBeenCalled();
    expect(result.current.running).toBe(false);
    expect(handledDraft('a-1')).toBe('job-1');
  });

  it('is put in only once, however often the stream says it ended', async () => {
    const { result, stream, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, done(), ended('succeeded'), ended('succeeded'));
    await advance(100);

    expect(handle.setDocument).toHaveBeenCalledTimes(1);
  });

  it('starts a check of every claim when there are sources and a model connection', async () => {
    const { result, stream, claims } = mount({ state: draftState({ running_job_id: 'job-1' }), claims: { canCheck: true } });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, done(), ended('succeeded'));

    await waitFor(() => expect(claims.checkNow).toHaveBeenCalledTimes(1));
  });

  it.each([
    ['no sources', { hasReadySource: false, connection: 'present' as const, canCheck: false }],
    ['no model connection', { hasReadySource: true, connection: 'none' as const, canCheck: false }],
  ])('starts no check with %s', async (_name, claims) => {
    const { result, stream, claims: state } = mount({ state: draftState({ running_job_id: 'job-1' }), claims });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, done(), ended('succeeded'));

    await waitFor(() => expect(result.current.notice?.kind).toBe('placed'));
    expect(state.checkNow).not.toHaveBeenCalled();
  });

  it('uses the last draft the server has when the stream ended without the text', async () => {
    const { result, stream, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));
    // The server now holds the finished draft.
    const held = finishedDraft({ job_id: 'job-1', markdown: '# Missed stream\n\nBody.', words: 3 });
    fakeBackend({ '/projects/p-1/articles/a-1/draft': draftState({ last: held }) });

    await emit(stream, ended('succeeded'));

    await waitFor(() => expect(handle.setDocument).toHaveBeenCalledTimes(1));
    expect(result.current.notice).toMatchObject({ kind: 'placed', words: 3 });
  });

  it('says so when the text cannot be had from anywhere', async () => {
    const { result, stream, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));
    fakeBackend({ '/projects/p-1/articles/a-1/draft': draftState() });

    await emit(stream, ended('succeeded'));

    await waitFor(() => expect(result.current.notice).toMatchObject({ kind: 'failed' }));
    expect(handle.setDocument).not.toHaveBeenCalled();
  });
});

describe('a draft that is done, in an article with text', () => {
  async function readyToChoose(claims: Setup['claims'] = {}) {
    const mounted = mount({ state: draftState({ running_job_id: 'job-1' }), article: WRITTEN, claims });
    await waitFor(() => expect(mounted.result.current.running).toBe(true));
    await emit(mounted.stream, done({ words: 42 }), ended('succeeded'));
    await waitFor(() => expect(mounted.result.current.notice?.kind).toBe('ready'));
    return mounted;
  }

  it('is offered, and the article is not touched until the writer chooses', async () => {
    const { result, handle, saving } = await readyToChoose();

    expect(result.current.notice).toMatchObject({ kind: 'ready', jobId: 'job-1', words: 42 });
    expect(handle.setDocument).not.toHaveBeenCalled();
    expect(handle.appendDocument).not.toHaveBeenCalled();
    expect(saving.saveNow).not.toHaveBeenCalled();
    expect(handledDraft('a-1')).toBeNull();
  });

  it('replaces the article after saving the text it had as a kept version, and saves the draft as one too', async () => {
    const { result, handle, calls, claims } = await readyToChoose({ canCheck: true });

    await act(() => result.current.replace());

    expect(calls).toEqual(['checkpoint', 'replace', 'checkpoint']);
    expect(handle.setDocument).toHaveBeenCalledWith(expect.objectContaining({ type: 'doc' }), { history: 'undoable' });
    expect(result.current.notice).toMatchObject({ kind: 'placed', how: 'replaced', words: 42 });
    expect(handledDraft('a-1')).toBe('job-1');
    expect(claims.checkNow).toHaveBeenCalledTimes(1);
    // The buttons that were pressed went with the notice, so the keyboard goes on in the article.
    expect(handle.focus).toHaveBeenCalled();
  });

  it('adds the draft below the writer\'s own text', async () => {
    const { result, handle, calls } = await readyToChoose();

    await act(() => result.current.addBelow());

    expect(handle.appendDocument).toHaveBeenCalledTimes(1);
    expect(handle.setDocument).not.toHaveBeenCalled();
    expect(calls).toEqual(['append', 'checkpoint']);
    expect(result.current.notice).toMatchObject({ kind: 'placed', how: 'added' });
    expect(handledDraft('a-1')).toBe('job-1');
    expect(handle.focus).toHaveBeenCalled();
  });

  it('is thrown away on request, and nothing is inserted or checked', async () => {
    const { result, handle, claims } = await readyToChoose({ canCheck: true });

    act(() => result.current.discard());

    expect(result.current.notice).toBeNull();
    expect(handle.setDocument).not.toHaveBeenCalled();
    expect(handle.appendDocument).not.toHaveBeenCalled();
    expect(claims.checkNow).not.toHaveBeenCalled();
    expect(handledDraft('a-1')).toBe('job-1');
    expect(handle.focus).toHaveBeenCalled();
  });

  it('is not put in twice by two clicks', async () => {
    const { result, handle } = await readyToChoose();

    await act(async () => {
      void result.current.addBelow();
      void result.current.addBelow();
    });

    expect(handle.appendDocument).toHaveBeenCalledTimes(1);
  });
});

describe('a draft that failed or was cancelled', () => {
  it('shows the server\'s sentence and remembers it was shown', async () => {
    const { result, stream, handle } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, ended('failed', 'The model connection refused the request.'));

    expect(result.current.notice).toEqual({ kind: 'failed', message: 'The model connection refused the request.', jobId: 'job-1' });
    expect(result.current.running).toBe(false);
    expect(handle.setDocument).not.toHaveBeenCalled();
    expect(handledDraft('a-1')).toBe('job-1');
  });

  it('says nothing for a draft that was cancelled', async () => {
    const { result, stream } = mount({ state: draftState({ running_job_id: 'job-1' }) });
    await waitFor(() => expect(result.current.running).toBe(true));

    await emit(stream, ended('cancelled'));

    expect(result.current.notice).toBeNull();
    expect(result.current.running).toBe(false);
  });
});

describe('a draft that finished while the editor was closed', () => {
  it('is offered, with its text, from what the server holds', async () => {
    const { result } = mount({ state: draftState({ last: finishedDraft({ finished_at: RECENTLY, words: 42 }) }), article: WRITTEN });

    await waitFor(() => expect(result.current.notice).toEqual({ kind: 'ready', jobId: 'job-draft-1', markdown: DRAFT_MARKDOWN, words: 42 }));
  });

  it('is not offered again once it has been dealt with', async () => {
    rememberHandledDraft('a-1', 'job-draft-1');
    const { result, backend } = mount({ state: draftState({ last: finishedDraft({ finished_at: RECENTLY }) }) });

    await waitFor(() => expect(backend.requests).toHaveLength(1));
    await advance(100);

    expect(result.current.notice).toBeNull();
  });

  it('is offered when a different one was dealt with before it', async () => {
    rememberHandledDraft('a-1', 'job-earlier');
    const { result } = mount({ state: draftState({ last: finishedDraft({ finished_at: RECENTLY }) }) });

    await waitFor(() => expect(result.current.notice?.kind).toBe('ready'));
  });

  it('is not offered when it finished more than a day ago', async () => {
    const stale = new Date(NOW.getTime() - OFFER_WINDOW_MS - 1000).toISOString();
    const { result, backend } = mount({ state: draftState({ last: finishedDraft({ finished_at: stale }) }) });

    await waitFor(() => expect(backend.requests).toHaveLength(1));
    await advance(100);

    expect(result.current.notice).toBeNull();
  });

  it('shows a failure once: the server\'s sentence, then never again', async () => {
    const state = draftState({ last: failedDraft('The draft stopped because the model sent nothing.', { finished_at: RECENTLY }) });
    const first = mount({ state });

    await waitFor(() => expect(first.result.current.notice).toEqual({ kind: 'failed', message: 'The draft stopped because the model sent nothing.', jobId: 'job-draft-1' }));
    expect(localStorage.getItem(KEY)).toBe('job-draft-1');
    first.unmount();

    const second = mount({ state });
    await waitFor(() => expect(second.backend.requests).toHaveLength(1));
    await advance(100);
    expect(second.result.current.notice).toBeNull();
  });

  it('is not offered when there was none, or when the server could not be asked', async () => {
    const none = mount();
    await waitFor(() => expect(none.backend.requests).toHaveLength(1));
    expect(none.result.current.notice).toBeNull();
    none.unmount();

    const stream = fakeEventSource();
    fakeBackend({ '/projects/p-1/articles/a-1/draft': () => refusal(500, 'Broken.') });
    const { result } = renderHook(() =>
      useDraft(ARTICLE, { editor: { current: null }, saving: fakeSaving(), claims: claimsState() }),
    );
    await advance(100);
    expect(result.current.notice).toBeNull();
    expect(result.current.running).toBe(false);
    expect(stream.closed()).toBe(false);
  });
});
