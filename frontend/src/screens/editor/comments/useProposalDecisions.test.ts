import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { CommentList, EditProposalOut } from '@/api/comments';
import type { EditorHandle, ReplaceResult } from '@/editor';
import { fakeBackend, refusal, type FakeBackend } from '@/test/backend';
import { comment, commentList, proposal, rangeTarget } from '@/test/comments';

import { useAction } from '../claims/useAction';

import { useProposalDecisions } from './useProposalDecisions';

afterEach(() => vi.unstubAllGlobals());

const REPLACED: ReplaceResult = { status: 'replaced' };
const STALE: ReplaceResult = { status: 'stale', reason: 'text-changed' };

const first = (overrides: Partial<EditProposalOut> = {}) => proposal({ id: 'x-1', comment_ids: ['m-1'], ...overrides });
const second = (overrides: Partial<EditProposalOut> = {}) =>
  proposal({ id: 'x-2', comment_ids: ['m-2'], target: rangeTarget({ start: 30, end: 40, quote: 'something' }), ...overrides });
const NUMBERS = new Map([['m-1', 1], ['m-2', 2]]);

function mount(decisionsAnswer: () => unknown = () => commentList(), { order = ['m-1', 'm-2'], list = commentList() as CommentList | null } = {}) {
  const backend = fakeBackend({ '/projects/p-1/proposals/decisions': decisionsAnswer });
  const handle = {
    replaceAnchor: vi.fn((..._arguments: unknown[]): ReplaceResult => REPLACED),
    replaceBlocks: vi.fn((..._arguments: unknown[]): ReplaceResult => REPLACED),
    replaceComment: vi.fn((..._arguments: unknown[]): ReplaceResult => REPLACED),
    undo: vi.fn(),
  };
  const adopt = vi.fn();
  const refresh = vi.fn(() => Promise.resolve());
  const afterPlacing = vi.fn(() => Promise.resolve());
  const hook = renderHook(() => {
    const action = useAction();
    const decisions = useProposalDecisions({
      projectId: 'p-1',
      editor: { current: handle as unknown as EditorHandle },
      list,
      order,
      numbers: NUMBERS,
      adopt,
      refresh,
      action,
      afterPlacing,
    });
    return { action, decisions };
  });
  return { ...hook, backend, handle, adopt, refresh, afterPlacing };
}

const sent = (backend: FakeBackend) => backend.commands.map((command) => (command.body as { decisions: unknown[] }).decisions);

describe('accepting', () => {
  it('places the edits from the end of the article towards the start and tells the server in that order', async () => {
    const { result, handle, backend, adopt, afterPlacing } = mount();

    await act(() => result.current.decisions.accept([first(), second()]));

    expect(handle.replaceAnchor.mock.calls.map(([anchor]) => (anchor as { start: number }).start)).toEqual([30, 0]);
    expect(sent(backend)).toEqual([
      [
        { proposal_id: 'x-2', decision: 'accepted' },
        { proposal_id: 'x-1', decision: 'accepted' },
      ],
    ]);
    expect(adopt).toHaveBeenCalled();
    expect(afterPlacing).toHaveBeenCalledTimes(1);
  });

  it('carries the comments the edit answers onto the new text, but none for a suggestion outside the selections', async () => {
    const { result, handle } = mount();

    await act(() => result.current.decisions.accept([first({ comment_ids: ['m-1', 'm-2'] }), second({ in_scope: false })]));

    const options = handle.replaceAnchor.mock.calls.map((call) => (call as unknown[])[2]);
    expect(options).toEqual([{ keepComments: [] }, { keepComments: ['m-1', 'm-2'] }]);
  });

  it('places an edit of blocks as blocks', async () => {
    const { result, handle } = mount();
    const target = { kind: 'blocks' as const, block_ids: ['a', 'b'], quote: 'A\n\nB' };

    await act(() => result.current.decisions.accept([first({ target, replacement: 'One.' })]));

    expect(handle.replaceBlocks).toHaveBeenCalledWith(['a', 'b'], 'A\n\nB', 'One.', { keepComments: ['m-1'] });
    expect(handle.replaceAnchor).not.toHaveBeenCalled();
  });

  it('reports an edit whose text moved on as stale, and does not accept it', async () => {
    const { result, handle, backend, afterPlacing } = mount();
    handle.replaceAnchor.mockReturnValueOnce(STALE);

    await act(() => result.current.decisions.accept([first()]));

    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'stale' }]]);
    expect(afterPlacing).not.toHaveBeenCalled();
  });

  it('takes back what it placed when the server could not be told, one step for each edit', async () => {
    const { result, handle, afterPlacing } = mount(() => refusal(409, 'Not now.'));
    handle.replaceAnchor.mockReturnValueOnce(REPLACED).mockReturnValueOnce(STALE);

    const worked = await act(() => result.current.decisions.accept([first(), second()]));

    expect(worked).toBe(false);
    expect(handle.undo).toHaveBeenCalledTimes(1);
    expect(result.current.action.error).toBe('Not now.');
    expect(afterPlacing).not.toHaveBeenCalled();
  });

  it('does nothing for nothing', async () => {
    const { result, backend } = mount();

    await act(() => result.current.decisions.accept([]));

    expect(backend.commands).toHaveLength(0);
  });

  it('is asked for from the editor\'s buttons by the id of a proposal, which is looked for in the list', async () => {
    const { result, handle, backend } = mount(undefined, { list: commentList([comment()], [first()]) });

    await act(() => result.current.decisions.choose('x-1', 'accept'));
    await act(() => result.current.decisions.choose('x-1', 'reject'));
    await act(() => result.current.decisions.choose('gone', 'reject'));

    expect(handle.replaceAnchor).toHaveBeenCalledTimes(1);
    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'accepted' }], [{ proposal_id: 'x-1', decision: 'rejected' }]]);
  });
});

describe('rejecting', () => {
  it('sends the decision and takes the answer', async () => {
    const answer = commentList([comment()]);
    const { result, backend, adopt, handle } = mount(() => answer);

    await act(() => result.current.decisions.reject([first(), second()]));

    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'rejected' }, { proposal_id: 'x-2', decision: 'rejected' }]]);
    expect(adopt).toHaveBeenCalledWith(answer);
    expect(handle.replaceAnchor).not.toHaveBeenCalled();
  });
});

describe('taking an edit back', () => {
  it('replaces what the comment\'s mark covers with the original, and tells the server', async () => {
    const { result, handle, backend } = mount();

    await act(() => result.current.decisions.undo([first({ status: 'accepted', original: 'Old text.', replacement: 'New **text**.' })]));

    expect(handle.replaceComment).toHaveBeenCalledWith('m-1', 'Old text.', { kind: 'range' }, 'New text.');
    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'undone' }]]);
  });

  it('uses the first comment of the edit whose mark is still in the article', async () => {
    const { result, handle } = mount(undefined, { order: ['m-2'] });

    await act(() => result.current.decisions.undo([first({ status: 'accepted', comment_ids: ['m-1', 'm-2'] })]));

    expect(handle.replaceComment.mock.calls[0]?.[0]).toBe('m-2');
  });

  it('tells the server only of what it took back, and says what it could not', async () => {
    const { result, handle, backend } = mount();
    handle.replaceComment.mockReturnValueOnce(REPLACED).mockReturnValueOnce(STALE);

    const worked = await act(() => result.current.decisions.undo([first({ status: 'accepted' }), second({ status: 'accepted' })]));

    expect(worked).toBe(false);
    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'undone' }]]);
    expect(result.current.action.error).toBe('The text changed since the edit was placed, so it cannot be taken back here. Use Undo in the toolbar instead.');
  });

  it('does not touch the article for an edit whose mark is gone', async () => {
    const { result, handle, backend } = mount(undefined, { order: [] });

    await act(() => result.current.decisions.undo([first({ status: 'accepted' })]));

    expect(handle.replaceComment).not.toHaveBeenCalled();
    expect(backend.commands).toHaveLength(0);
    expect(result.current.action.error).not.toBeNull();
  });

  it('puts the edit back when the server could not be told', async () => {
    const { result, handle } = mount(() => refusal(409, 'Not now.'));

    await act(() => result.current.decisions.undo([first({ status: 'accepted' })]));

    expect(handle.undo).toHaveBeenCalledTimes(1);
  });
});

describe('edits whose text has changed', () => {
  it('are reported to the server as stale, and the list it answers with is taken', async () => {
    const { result, backend, adopt } = mount();

    act(() => result.current.decisions.markStale(['x-1', 'x-2']));

    await vi.waitFor(() => expect(adopt).toHaveBeenCalled());
    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'stale' }, { proposal_id: 'x-2', decision: 'stale' }]]);
  });

  it('are left alone when the editor itself has just placed them', async () => {
    const { result, backend } = mount();
    await act(() => result.current.decisions.accept([first()]));
    backend.commands.length = 0;

    act(() => result.current.decisions.markStale(['x-1']));

    expect(backend.commands).toHaveLength(0);
  });

  it('are reported again after they were taken back, since the text can change once more', async () => {
    const { result, backend } = mount();
    await act(() => result.current.decisions.accept([first()]));
    await act(() => result.current.decisions.undo([first({ status: 'accepted' })]));
    backend.commands.length = 0;

    act(() => result.current.decisions.markStale(['x-1']));

    await vi.waitFor(() => expect(backend.commands).toHaveLength(1));
  });

  it('make the list be read again when the server will not take the report', async () => {
    const { result, refresh } = mount(() => refusal(409, 'Already decided.'));

    act(() => result.current.decisions.markStale(['x-1']));

    await vi.waitFor(() => expect(refresh).toHaveBeenCalled());
  });
});
