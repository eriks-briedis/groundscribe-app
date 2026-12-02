import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { ArticleClaims } from '@/api/claims';
import type { Source } from '@/api/sources';
import { claim as claimMark, doc, paragraph, text } from '@/editor/testing';
import { fakeBackend, fakeEventSource, noConnection, noContent, refusal, type FakeBackend, type RecordedRequest } from '@/test/backend';
import { claim, claimList, fakeEditor, fakeSaving } from '@/test/claims';
import { connection } from '@/test/connections';
import { ARTICLE as REF } from '@/test/projects';
import { source } from '@/test/sources';

import type { SaveStatus } from '../documentSaver';

import { AUTO_CHECK_INTERVAL_MS, AUTO_CHECK_QUIET_MS } from './shouldAutoCheck';
import { REFRESH_DELAY_MS } from './useClaimList';
import { useArticleClaims } from './useArticleClaims';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const ARTICLE = doc(paragraph('b1', text('One. '), text('alpha', claimMark('c-1')), text(' two '), text('beta', claimMark('c-2'))));
const STARTED = () => new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202 });

interface Server {
  list: ArticleClaims;
  connected: boolean;
  check: (request: RecordedRequest) => unknown;
}

/** A server whose claims, connection and answer to a check the test can change as it goes. */
function server(list: ArticleClaims, extra: Record<string, unknown> = {}) {
  const state: Server = { list, connected: true, check: STARTED };
  const backend = fakeBackend({
    '/projects/p-1/articles/a-1/claims': () => state.list,
    '/projects/p-1/articles/a-1/claims/check': (request: RecordedRequest) => state.check(request),
    '/settings/model-connection': () => ({ connection: state.connected ? connection() : null }),
    ...extra,
  });
  return { state, backend };
}

const reads = (backend: FakeBackend) => backend.requests.filter((request) => request.method === 'GET' && request.path === '/projects/p-1/articles/a-1/claims').length;
const checks = (backend: FakeBackend) => backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/claims/check');

const READY: Source = source();

interface Props {
  status: SaveStatus;
  sources: readonly Source[];
}

function mount(overrides: { editor?: ReturnType<typeof fakeEditor>; saving?: ReturnType<typeof fakeSaving>; status?: SaveStatus } = {}) {
  const editor = overrides.editor ?? fakeEditor(ARTICLE);
  const saving = overrides.saving ?? fakeSaving();
  const hook = renderHook(
    ({ status, sources }: Props) => useArticleClaims(REF, { editor: editor.ref, saving: { ...saving, status }, sources }),
    { initialProps: { status: overrides.status ?? 'saved', sources: [READY] } as Props },
  );
  return { ...hook, editor, saving };
}

const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

describe('loading the claims', () => {
  it('reads the list when the editor opens and names each claim\'s state the way the editor does', async () => {
    server(
      claimList([
        claim({ id: 'c-1', state: 'evidence_linked' }),
        claim({ id: 'c-2', state: 'needs_rechecking' }),
        claim({ id: 'c-3', state: 'unsupported' }),
        claim({ id: 'c-4', state: 'contradicted' }),
        claim({ id: 'c-5', state: 'unchecked' }),
        claim({ id: 'c-6', state: 'resolved' }),
      ]),
    );
    const { result } = mount();

    await waitFor(() => expect(result.current.loaded).toBe(true));
    expect(result.current.claimStates).toEqual({
      'c-1': 'evidence',
      'c-2': 'recheck',
      'c-3': 'unsupported',
      'c-4': 'contradicted',
      'c-5': 'unchecked',
      'c-6': 'resolved',
    });
    expect(result.current.counts.contradicted).toBe(1);
    expect(result.current.byId.get('c-2')?.state).toBe('needs_rechecking');
  });

  it('is not held up by a list that cannot be read', async () => {
    server(claimList([]), { '/projects/p-1/articles/a-1/claims': () => refusal(500, 'Broken.') });
    const { result } = mount();

    await advance(100);

    expect(result.current.loaded).toBe(false);
    expect(result.current.claims).toEqual([]);
  });

  it('says the first read failed, and reads again on request', async () => {
    let failing = true;
    server(claimList([claim()]), { '/projects/p-1/articles/a-1/claims': () => (failing ? refusal(500, 'Broken.') : claimList([claim()])) });
    const { result } = mount();
    await waitFor(() => expect(result.current.loadFailed).toBe(true));

    failing = false;
    act(() => result.current.reload());

    await waitFor(() => expect(result.current.loaded).toBe(true));
    expect(result.current.loadFailed).toBe(false);
  });

  it('reads again after the next save when the first read failed', async () => {
    let failing = true;
    server(claimList([claim()]), { '/projects/p-1/articles/a-1/claims': () => (failing ? refusal(500, 'Broken.') : claimList([claim()])) });
    const { result, rerender } = mount();
    await waitFor(() => expect(result.current.loadFailed).toBe(true));

    failing = false;
    rerender({ status: 'unsaved', sources: [READY] });
    rerender({ status: 'saved', sources: [READY] });
    await advance(REFRESH_DELAY_MS);

    await waitFor(() => expect(result.current.loaded).toBe(true));
    expect(result.current.loadFailed).toBe(false);
  });

  it('does not call a later failed read a failed load once there is a list', async () => {
    let failing = false;
    server(claimList([claim()]), { '/projects/p-1/articles/a-1/claims': () => (failing ? refusal(500, 'Broken.') : claimList([claim()])) });
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    failing = true;
    act(() => result.current.reload());
    await advance(100);

    expect(result.current.loaded).toBe(true);
    expect(result.current.loadFailed).toBe(false);
  });
});

describe('reading the list again', () => {
  it('does after the text has been saved, once, when things have been quiet for a moment', async () => {
    const { backend } = server(claimList([claim()]));
    const { result, rerender } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));
    const before = reads(backend);

    rerender({ status: 'unsaved', sources: [READY] });
    rerender({ status: 'saving', sources: [READY] });
    await advance(REFRESH_DELAY_MS * 2);
    expect(reads(backend)).toBe(before);

    rerender({ status: 'saved', sources: [READY] });
    await advance(REFRESH_DELAY_MS - 1);
    expect(reads(backend)).toBe(before);
    await advance(1);
    expect(reads(backend)).toBe(before + 1);
  });

  it('does after a claim action, whether it worked or was refused', async () => {
    const { backend } = server(claimList([claim()]), {
      '/projects/p-1/articles/a-1/claims/c-1/reopen': () => refusal(409, 'Not resolved.'),
      '/projects/p-1/articles/a-1/claims/c-1/evidence/e-1': claim(),
    });
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));
    const before = reads(backend);

    await act(() => result.current.removeLink('c-1', 'e-1'));
    await waitFor(() => expect(reads(backend)).toBe(before + 1));
    await act(() => expect(result.current.reopen('c-1')).rejects.toMatchObject({ status: 409 }));
    await waitFor(() => expect(reads(backend)).toBe(before + 2));
  });

  it('does when a source has been read, and not for one that was already', async () => {
    const { backend } = server(claimList([claim()]));
    const { result, rerender } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));
    const before = reads(backend);

    rerender({ status: 'saved', sources: [READY] });
    await advance(REFRESH_DELAY_MS);
    expect(reads(backend)).toBe(before);

    rerender({ status: 'saved', sources: [READY, source({ id: 's-2', name: 'retrieval-results.csv' })] });
    await advance(REFRESH_DELAY_MS);
    expect(reads(backend)).toBe(before + 1);
  });

  it('keeps the newest answer when an older one arrives late', async () => {
    let answers = 0;
    const slow = claimList([claim({ id: 'c-1', state: 'unchecked' })]);
    const fresh = claimList([claim({ id: 'c-1', state: 'contradicted' })]);
    server(claimList([]), {
      '/projects/p-1/articles/a-1/claims': () => {
        answers += 1;
        return answers === 1 ? new Promise((resolve) => setTimeout(() => resolve(slow), 500)) : fresh;
      },
    });
    const { result, rerender } = mount();

    rerender({ status: 'unsaved', sources: [READY] });
    rerender({ status: 'saved', sources: [READY] });
    await advance(REFRESH_DELAY_MS);
    await waitFor(() => expect(result.current.counts.contradicted).toBe(1));
    await advance(600);

    expect(result.current.counts.contradicted).toBe(1);
    expect(result.current.counts.unchecked).toBe(0);
  });
});

describe('placing the claims a check proposed', () => {
  const proposed = (id: string, quote: string) =>
    claim({ id, attached: false, pending_anchor: { block_id: 'b1', start: 5, end: 5 + quote.length, quote } });

  it('hands them to the editor with their anchors and does not hand the same one twice', async () => {
    const { state, backend } = server(claimList([], { pending: [proposed('c-9', 'alpha')] }));
    const editor = fakeEditor(ARTICLE);
    const { result, rerender } = mount({ editor });

    await waitFor(() => expect(editor.handle.applyClaims).toHaveBeenCalledTimes(1));
    expect(editor.handle.applyClaims).toHaveBeenCalledWith([
      { claimId: 'c-9', anchor: { blockId: 'b1', start: 5, end: 10, quote: 'alpha' } },
    ]);

    // The save has not gone through yet, so the server still lists it as proposed.
    rerender({ status: 'unsaved', sources: [READY] });
    rerender({ status: 'saved', sources: [READY] });
    await advance(REFRESH_DELAY_MS);
    await waitFor(() => expect(reads(backend)).toBeGreaterThan(1));
    expect(editor.handle.applyClaims).toHaveBeenCalledTimes(1);

    state.list = claimList([proposed('c-10', 'beta')].map((each) => ({ ...each, attached: true })), { pending: [proposed('c-9', 'alpha'), proposed('c-10', 'beta')] });
    rerender({ status: 'unsaved', sources: [READY] });
    rerender({ status: 'saved', sources: [READY] });
    await advance(REFRESH_DELAY_MS);
    await waitFor(() => expect(editor.handle.applyClaims).toHaveBeenCalledTimes(2));
    expect(editor.handle.applyClaims.mock.calls[1]?.[0]).toEqual([
      { claimId: 'c-10', anchor: { blockId: 'b1', start: 5, end: 9, quote: 'beta' } },
    ]);
    expect(result.current.loaded).toBe(true);
  });

  it('discards a proposal whose text has changed, and reads the list again', async () => {
    const { backend } = server(claimList([], { pending: [proposed('c-9', 'alpha'), proposed('c-8', 'gone')] }), {
      '/projects/p-1/articles/a-1/claims/c-8': () => noContent(),
    });
    const editor = fakeEditor(ARTICLE, { applied: ['c-9'], stale: ['c-8'] });
    mount({ editor });

    await waitFor(() => expect(backend.commands).toContainEqual(expect.objectContaining({ method: 'DELETE', path: '/projects/p-1/articles/a-1/claims/c-8' })));
    expect(backend.commands.filter((command) => command.method === 'DELETE')).toHaveLength(1);
  });

  it('does not place while another tab is in front, and places when this one comes to the front, after reading the list again', async () => {
    const hidden = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    const { backend } = server(claimList([], { pending: [proposed('c-9', 'alpha')] }));
    const editor = fakeEditor(ARTICLE);
    const { result } = mount({ editor });
    await waitFor(() => expect(result.current.loaded).toBe(true));
    await advance(REFRESH_DELAY_MS * 2);
    expect(editor.handle.applyClaims).not.toHaveBeenCalled();
    const before = reads(backend);

    hidden.mockReturnValue('visible');
    act(() => void document.dispatchEvent(new Event('visibilitychange')));

    await waitFor(() => expect(editor.handle.applyClaims).toHaveBeenCalledTimes(1));
    expect(reads(backend)).toBe(before + 1);
    hidden.mockRestore();
  });

  it.each<SaveStatus>(['unsaved', 'saving', 'offline', 'conflict'])('does not place while the text is %s, and does once it is saved', async (status) => {
    const { backend } = server(claimList([], { pending: [proposed('c-9', 'alpha')] }));
    const editor = fakeEditor(ARTICLE);
    const { result, rerender } = mount({ editor, status });
    await waitFor(() => expect(result.current.loaded).toBe(true));
    await advance(100);
    expect(editor.handle.applyClaims).not.toHaveBeenCalled();

    rerender({ status: 'saved', sources: [READY] });

    await waitFor(() => expect(editor.handle.applyClaims).toHaveBeenCalledTimes(1));
    expect(backend.commands).toEqual([]);
  });

  it('leaves a proposal alone that the article already marks', async () => {
    server(claimList([], { pending: [proposed('c-1', 'alpha'), proposed('c-9', 'beta')] }));
    const editor = fakeEditor(ARTICLE);
    mount({ editor });

    await waitFor(() => expect(editor.handle.applyClaims).toHaveBeenCalledTimes(1));
    expect(editor.handle.applyClaims).toHaveBeenCalledWith([{ claimId: 'c-9', anchor: { blockId: 'b1', start: 5, end: 9, quote: 'beta' } }]);
  });

  it('does nothing to the editor when there is nothing proposed', async () => {
    server(claimList([claim()]));
    const editor = fakeEditor(ARTICLE);
    const { result } = mount({ editor });

    await waitFor(() => expect(result.current.loaded).toBe(true));
    expect(editor.handle.applyClaims).not.toHaveBeenCalled();
  });
});

describe('asking for a check', () => {
  it('sends the newest text first, and asks only once it is saved', async () => {
    const { backend } = server(claimList([claim()]));
    let saved: () => void = () => undefined;
    const saving = fakeSaving({ saveBeforeLeaving: vi.fn(() => new Promise<void>((resolve) => (saved = resolve))) });
    fakeEventSource();
    const { result } = mount({ saving });
    await waitFor(() => expect(result.current.loaded).toBe(true));

    let asked: Promise<void> = Promise.resolve();
    act(() => {
      asked = result.current.checkNow();
    });
    await advance(50);
    expect(saving.saveBeforeLeaving).toHaveBeenCalledTimes(1);
    expect(checks(backend)).toHaveLength(0);

    saved();
    await act(() => asked);
    expect(checks(backend)).toHaveLength(1);
    expect(checks(backend)[0]?.body).toEqual({ scope: 'all', claim_ids: null });
  });

  it('asks for exactly one claim when that claim is rechecked', async () => {
    const { backend } = server(claimList([claim()]));
    fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    await act(() => result.current.recheck('c-1'));

    expect(checks(backend)[0]?.body).toEqual({ scope: 'claims', claim_ids: ['c-1'] });
  });

  it('is not asked again while a check is running', async () => {
    const { backend } = server(claimList([claim()]));
    fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));

    await act(() => result.current.checkNow());
    expect(result.current.check.running).toBe(true);
    await act(() => result.current.checkNow());

    expect(checks(backend)).toHaveLength(1);
  });

  it('follows the job: progress is shown and the list read again, and the end is told', async () => {
    const { state, backend } = server(claimList([claim({ state: 'unchecked' })]));
    const stream = fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));
    await act(() => result.current.checkNow());
    expect(stream.url()).toMatch(/\/jobs\/job-1\/events$/);
    const before = reads(backend);

    act(() => stream.emit({ event: 'claims.progress', data: { payload: { done: 1, total: 3 } } }));
    expect(result.current.check.progress).toEqual({ done: 1, total: 3 });
    await advance(REFRESH_DELAY_MS);
    expect(reads(backend)).toBe(before + 1);

    state.list = claimList([claim({ state: 'evidence_linked' })], {
      check: { running_job_id: null, last: { finished_at: '2026-03-01T12:00:00Z', revision_ordinal: 4, checked: 1, proposed: 0, discarded: 0, error: null } },
    });
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));

    expect(result.current.check).toMatchObject({ running: false, progress: null, error: null });
    await waitFor(() => expect(result.current.check.last?.revision_ordinal).toBe(4));
    expect(result.current.claimStates['c-1']).toBe('evidence');
    expect(stream.closed()).toBe(true);
  });

  it('says why a check stopped, in the server\'s words', async () => {
    server(claimList([claim()]));
    const stream = fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));
    await act(() => result.current.checkNow());

    act(() =>
      stream.emit({ event: 'job.status', data: { status: 'failed', terminal: true, error_message: 'The check stopped: the model did not answer.' } }),
    );

    expect(result.current.check.running).toBe(false);
    expect(result.current.check.error).toBe('The check stopped: the model did not answer.');
  });

  it('shows the error of the last check from the server when this page did not run it', async () => {
    server(
      claimList([claim()], {
        check: { running_job_id: null, last: { finished_at: '2026-03-01T12:00:00Z', revision_ordinal: 4, checked: 0, proposed: 0, discarded: 0, error: 'The check stopped: no answer.' } },
      }),
    );
    const { result } = mount();

    await waitFor(() => expect(result.current.check.error).toBe('The check stopped: no answer.'));
  });

  it('follows a check that was already running when the page opened', async () => {
    server(claimList([claim()], { check: { running_job_id: 'job-7', last: null } }));
    const stream = fakeEventSource();
    const { result } = mount();

    await waitFor(() => expect(result.current.check.running).toBe(true));
    expect(stream.url()).toMatch(/job-7/);
  });

  it('says there is no model connection when the server says so, and does not ask again', async () => {
    const { state } = server(claimList([claim()]));
    state.check = () => noConnection();
    fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));

    await act(() => result.current.checkNow());

    expect(result.current.connection).toBe('none');
    expect(result.current.canCheck).toBe(false);
    expect(result.current.check.running).toBe(false);
  });

  it('tells how long to wait when checks come too fast', async () => {
    const { state } = server(claimList([claim()]));
    state.check = () => refusal(429, 'Too many checks.', { 'Retry-After': '30' });
    const { result } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));

    await act(() => result.current.checkNow());

    expect(result.current.check.waitUntil).toBe(Date.now() + 30_000);
    expect(result.current.check.error).toBeNull();
  });

  it('says so when a check could not be started', async () => {
    const { state } = server(claimList([claim()]));
    state.check = () => refusal(404, 'Not found.');
    const { result } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));

    await act(() => result.current.checkNow());

    expect(result.current.check.error).toBe('Not found.');
  });
});

describe('the notice about a check that left results out', () => {
  async function checking() {
    server(claimList([claim()]));
    const stream = fakeEventSource();
    const hook = mount();
    await waitFor(() => expect(hook.result.current.canCheck).toBe(true));
    await act(() => hook.result.current.checkNow());
    return { ...hook, stream };
  }
  const checked = (extra: Record<string, unknown>) => ({
    event: 'claims.checked',
    data: { payload: { checked: 2, proposed: 0, discarded: 0, unjudged: 0, revision_ordinal: 14, note: '', ...extra } },
  });

  it('is kept when results were discarded', async () => {
    const { result, stream } = await checking();

    act(() => stream.emit(checked({ discarded: 2 })));

    expect(result.current.notice).toEqual({ discarded: 2 });
  });

  it('goes when the next check ends without discards', async () => {
    const { result, stream } = await checking();
    act(() => stream.emit(checked({ discarded: 1 })));
    expect(result.current.notice).not.toBeNull();

    act(() => stream.emit(checked({ discarded: 0 })));

    expect(result.current.notice).toBeNull();
  });

  it('is not shown for a check that had nothing to check against', async () => {
    const { result, stream } = await checking();

    act(() => stream.emit(checked({ discarded: 3, note: 'no_sources' })));

    expect(result.current.notice).toBeNull();
  });
});

describe('selecting claims', () => {
  it('selects a claim and finds it among the listed ones', async () => {
    server(claimList([claim({ id: 'c-1' }), claim({ id: 'c-2' })]));
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    act(() => result.current.select('c-2'));
    expect(result.current.selected?.id).toBe('c-2');

    act(() => result.current.select(null));
    expect(result.current.selected).toBeNull();
  });

  it('has no selected claim for an id the server does not list', async () => {
    server(claimList([claim({ id: 'c-1' })]));
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    act(() => result.current.select('c-unknown'));

    expect(result.current.selected).toBeNull();
  });

  it('jumps to the next claim in a state in the order of the document and scrolls to it', async () => {
    server(claimList([claim({ id: 'c-2', state: 'contradicted' }), claim({ id: 'c-1', state: 'contradicted' })]));
    const { result, editor } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    act(() => result.current.jumpTo('contradicted'));
    expect(result.current.selectedId).toBe('c-1');
    expect(editor.handle.scrollToAnnotation).toHaveBeenLastCalledWith('claim', 'c-1');

    act(() => result.current.jumpTo('contradicted'));
    expect(result.current.selectedId).toBe('c-2');
    act(() => result.current.jumpTo('contradicted'));
    expect(result.current.selectedId).toBe('c-1');
  });

  it('takes the mark out of the article and deselects when the writer says it is not a factual claim', async () => {
    server(claimList([claim({ id: 'c-1' })]));
    const { result, editor } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));
    act(() => result.current.select('c-1'));

    act(() => result.current.unmark('c-1'));

    expect(editor.handle.removeAnnotation).toHaveBeenCalledWith('claim', 'c-1');
    expect(result.current.selectedId).toBeNull();
    // The button that asked is gone with the panel, so the article is given the focus.
    expect(editor.handle.focus).toHaveBeenCalled();
  });
});

describe('the actions on a claim', () => {
  it('sends each to the server with what the writer chose', async () => {
    const { backend } = server(claimList([claim()]), {
      '/projects/p-1/articles/a-1/claims/c-1/evidence': claim(),
      '/projects/p-1/articles/a-1/claims/c-1/resolve': claim({ state: 'resolved' }),
    });
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    await act(() => result.current.attach('c-1', { source_id: 's-1', revision_ordinal: 1, segment_ordinal: 0 }));
    await act(() => result.current.resolve('c-1', 'other', 'Reviewed by hand.'));

    expect(backend.commands.map((command) => [command.path, command.body])).toEqual([
      ['/projects/p-1/articles/a-1/claims/c-1/evidence', { source_id: 's-1', revision_ordinal: 1, segment_ordinal: 0 }],
      ['/projects/p-1/articles/a-1/claims/c-1/resolve', { reason: 'other', note: 'Reviewed by hand.' }],
    ]);
  });
});

describe('checking by itself after a pause', () => {
  const WANTING = claimList([claim({ id: 'c-1', state: 'unchecked', updated_at: '2026-03-01T10:00:00Z' })]);

  async function paused() {
    const hook = server(WANTING);
    const stream = fakeEventSource();
    const mounted = mount();
    await waitFor(() => expect(mounted.result.current.connection).toBe('present'));
    await waitFor(() => expect(mounted.result.current.loaded).toBe(true));
    return { ...hook, ...mounted, stream };
  }

  const finishedNow = () => ({ finished_at: new Date().toISOString(), revision_ordinal: 4, checked: 1, proposed: 0, discarded: 0, error: null });

  /** The writer types, and the text is saved. */
  const edited = (rerender: (props: Props) => void) => {
    act(() => rerender({ status: 'unsaved', sources: [READY] }));
    act(() => rerender({ status: 'saved', sources: [READY] }));
  };

  it('asks for the claims that want it after twenty seconds with the text saved', async () => {
    const { backend } = await paused();

    await advance(AUTO_CHECK_QUIET_MS - 1000);
    expect(checks(backend)).toHaveLength(0);
    await advance(1500);

    expect(checks(backend)).toHaveLength(1);
    expect(checks(backend)[0]?.body).toEqual({ scope: 'open', claim_ids: null });
  });

  it('starts the twenty seconds again when the writer types', async () => {
    const { backend, rerender } = await paused();
    await advance(AUTO_CHECK_QUIET_MS - 5000);

    edited(rerender);
    await advance(AUTO_CHECK_QUIET_MS - 1000);
    expect(checks(backend)).toHaveLength(0);
    await advance(1500);

    expect(checks(backend)).toHaveLength(1);
  });

  it('does not ask again within two minutes, and does once they have passed', async () => {
    const { backend, rerender, stream, result } = await paused();
    await advance(AUTO_CHECK_QUIET_MS + 500);
    expect(checks(backend)).toHaveLength(1);
    const first = Date.now();
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));
    await waitFor(() => expect(result.current.check.running).toBe(false));

    edited(rerender);
    await advance(AUTO_CHECK_QUIET_MS + 500);
    expect(checks(backend)).toHaveLength(1);

    await advance(first + AUTO_CHECK_INTERVAL_MS - Date.now() + 500);
    expect(checks(backend)).toHaveLength(2);
  });

  it('does not ask while the page is hidden, and does when it comes back', async () => {
    const { backend } = await paused();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    act(() => void document.dispatchEvent(new Event('visibilitychange')));

    await advance(AUTO_CHECK_QUIET_MS + 1000);
    expect(checks(backend)).toHaveLength(0);

    visibility.mockReturnValue('visible');
    act(() => void document.dispatchEvent(new Event('visibilitychange')));
    await advance(100);
    expect(checks(backend)).toHaveLength(1);
  });

  it('does not ask without a model connection', async () => {
    const { backend, state } = server(WANTING);
    state.connected = false;
    fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.connection).toBe('none'));

    await advance(AUTO_CHECK_QUIET_MS * 2);

    expect(checks(backend)).toHaveLength(0);
  });

  it('does not ask without a source that was read', async () => {
    const { backend } = server(WANTING);
    fakeEventSource();
    const editor = fakeEditor(ARTICLE);
    const hook = renderHook(() => useArticleClaims(REF, { editor: editor.ref, saving: fakeSaving(), sources: [] }));
    await waitFor(() => expect(hook.result.current.loaded).toBe(true));
    await waitFor(() => expect(hook.result.current.connection).toBe('present'));

    await advance(AUTO_CHECK_QUIET_MS * 2);

    expect(checks(backend)).toHaveLength(0);
  });

  it('does not ask when the only source is an existing draft', async () => {
    const { backend } = server(WANTING);
    fakeEventSource();
    const editor = fakeEditor(ARTICLE);
    const hook = renderHook(() => useArticleClaims(REF, { editor: editor.ref, saving: fakeSaving(), sources: [source({ role: 'draft' })] }));
    await waitFor(() => expect(hook.result.current.loaded).toBe(true));
    await waitFor(() => expect(hook.result.current.connection).toBe('present'));

    await advance(AUTO_CHECK_QUIET_MS * 2);

    expect(checks(backend)).toHaveLength(0);
    expect(hook.result.current.hasReadySource).toBe(false);
    expect(hook.result.current.canCheck).toBe(false);
    expect(hook.result.current.draftSources).toEqual(new Set(['s-1']));
  });

  it('asks again for a claim that was changed while the last check ran, which that check did not judge', async () => {
    const changedDuringCheck = claim({ id: 'c-1', state: 'needs_rechecking', checked_at: '2026-03-01T09:00:00Z', updated_at: '2026-03-01T10:10:00Z' });
    const { backend } = server(claimList([changedDuringCheck], { check: { running_job_id: null, last: { ...finishedNow(), finished_at: '2026-03-01T10:30:00Z' } } }));
    fakeEventSource();
    const { result } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    await advance(AUTO_CHECK_QUIET_MS + 500);

    expect(checks(backend)).toHaveLength(1);
    expect(checks(backend)[0]?.body).toEqual({ scope: 'open', claim_ids: null });
  });

  it('asks once more after a check that left results out, and once more only after another one that did', async () => {
    const left = (finished_at: string) => ({ ...finishedNow(), finished_at, discarded: 1 });
    const newlyMarked = [claim({ id: 'c-1', state: 'unchecked', updated_at: '2026-03-01T10:10:00Z' })];
    const { state, backend } = server(claimList(newlyMarked, { check: { running_job_id: null, last: left('2026-03-01T10:30:00Z') } }));
    const stream = fakeEventSource();
    const { result, rerender } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));
    await waitFor(() => expect(result.current.connection).toBe('present'));

    await advance(AUTO_CHECK_QUIET_MS + 500);
    expect(checks(backend)).toHaveLength(1);
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));
    await waitFor(() => expect(result.current.check.running).toBe(false));

    // The server has not answered with the newer check yet: the same one must not be followed twice.
    edited(rerender);
    await advance(AUTO_CHECK_INTERVAL_MS + AUTO_CHECK_QUIET_MS);
    expect(checks(backend)).toHaveLength(1);

    state.list = claimList(newlyMarked, { check: { running_job_id: null, last: left('2026-03-01T10:45:00Z') } });
    edited(rerender);
    await advance(REFRESH_DELAY_MS);
    await waitFor(() => expect(result.current.check.last?.finished_at).toBe('2026-03-01T10:45:00Z'));
    await advance(AUTO_CHECK_INTERVAL_MS + AUTO_CHECK_QUIET_MS);
    expect(checks(backend)).toHaveLength(2);
  });

  it('stops after a failure, and starts again once a check the writer asked for has worked', async () => {
    const { backend, state, rerender, stream, result } = await paused();
    state.check = () => refusal(500, 'Broken.');
    await advance(AUTO_CHECK_QUIET_MS + 500);
    expect(checks(backend)).toHaveLength(1);
    expect(result.current.check.error).toBe('Broken.');

    edited(rerender);
    await advance(AUTO_CHECK_INTERVAL_MS + AUTO_CHECK_QUIET_MS);
    expect(checks(backend)).toHaveLength(1);

    state.check = STARTED;
    await act(() => result.current.checkNow());
    state.list = claimList(WANTING.claims, { check: { running_job_id: null, last: finishedNow() } });
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } }));
    await waitFor(() => expect(result.current.check.last).not.toBeNull());
    expect(checks(backend)).toHaveLength(2);

    // The writer changes a sentence after that check ended.
    state.list = claimList([claim({ id: 'c-1', state: 'needs_rechecking', updated_at: new Date(Date.now() + 1000).toISOString() })], {
      check: { running_job_id: null, last: finishedNow() },
    });
    edited(rerender);
    await advance(REFRESH_DELAY_MS);
    await waitFor(() => expect(result.current.claims[0]?.state).toBe('needs_rechecking'));
    await advance(AUTO_CHECK_INTERVAL_MS + AUTO_CHECK_QUIET_MS);
    expect(checks(backend)).toHaveLength(3);
  });

  it('stops after a check it started failed', async () => {
    const { backend, rerender, stream, result } = await paused();
    await advance(AUTO_CHECK_QUIET_MS + 500);
    act(() => stream.emit({ event: 'job.status', data: { status: 'failed', terminal: true, error_message: 'The check stopped: no answer.' } }));
    await waitFor(() => expect(result.current.check.running).toBe(false));

    edited(rerender);
    await advance(AUTO_CHECK_INTERVAL_MS + AUTO_CHECK_QUIET_MS);

    expect(checks(backend)).toHaveLength(1);
  });
});

describe('leaving', () => {
  it('closes the stream, and leaves no timer behind', async () => {
    server(claimList([claim()]));
    const stream = fakeEventSource();
    const { result, unmount, rerender } = mount();
    await waitFor(() => expect(result.current.canCheck).toBe(true));
    await act(() => result.current.checkNow());
    rerender({ status: 'unsaved', sources: [READY] });
    rerender({ status: 'saved', sources: [READY] });

    unmount();

    expect(stream.closed()).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });
});

