import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { CommentList, EditProposalOut } from '@/api/comments';
import type { EditorHandle, ReplaceResult } from '@/editor';
import { fakeBackend, refusal, type FakeBackend } from '@/test/backend';
import { blocksTarget, comment, commentList, proposal, rangeTarget } from '@/test/comments';
import { ARTICLE } from '@/test/projects';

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
  const backend = fakeBackend({ '/projects/p-1/articles/a-1/proposals/decisions': decisionsAnswer });
  const handle = {
    replaceProposal: vi.fn((..._arguments: unknown[]): ReplaceResult => REPLACED),
    replaceComment: vi.fn((..._arguments: unknown[]): ReplaceResult => REPLACED),
    undo: vi.fn(),
  };
  const adopt = vi.fn();
  const refresh = vi.fn(() => Promise.resolve());
  const afterPlacing = vi.fn(() => Promise.resolve());
  const hook = renderHook(() => {
    const action = useAction();
    const decisions = useProposalDecisions({
      article: ARTICLE,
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

    expect(handle.replaceProposal.mock.calls.map(([edit]) => (edit as { target: { anchor: { start: number } } }).target.anchor.start)).toEqual([30, 0]);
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

    const answered = handle.replaceProposal.mock.calls.map(([edit]) => (edit as { commentIds: string[] }).commentIds);
    expect(answered).toEqual([[], ['m-1', 'm-2']]);
  });

  it('places an edit of blocks as the editor reads it, with the way they are replaced', async () => {
    const { result, handle } = mount();
    const target = blocksTarget({ block_ids: ['a', 'b'], quote: 'A\n\nB', in_place: true });

    await act(() => result.current.decisions.accept([first({ target, replacement: 'One.\n\nTwo.' })]));

    expect(handle.replaceProposal).toHaveBeenCalledWith({
      target: { kind: 'blocks', blockIds: ['a', 'b'], quote: 'A\n\nB', inPlace: true },
      replacement: 'One.\n\nTwo.',
      commentIds: ['m-1'],
    });
  });

  it('reports an edit whose text moved on as stale, and does not accept it', async () => {
    const { result, handle, backend, afterPlacing } = mount();
    handle.replaceProposal.mockReturnValueOnce(STALE);

    await act(() => result.current.decisions.accept([first()]));

    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'stale' }]]);
    expect(afterPlacing).not.toHaveBeenCalled();
  });

  it('leaves the article alone when the server could not be told, and holds the decision for another try', async () => {
    const { result, handle, refresh, afterPlacing } = mount(() => refusal(409, 'Not now.'), { list: commentList([comment()], [first(), second()]) });
    handle.replaceProposal.mockReturnValueOnce(REPLACED).mockReturnValueOnce(STALE);

    await act(() => result.current.decisions.accept([first(), second()]));

    expect(handle.undo).not.toHaveBeenCalled();
    expect(result.current.decisions.unsent).toEqual(new Map([['x-1', 'Not now.'], ['x-2', 'Not now.']]));
    expect(result.current.decisions.held).toEqual(new Set(['x-1', 'x-2']));
    expect(result.current.action.error).toBeNull();
    expect(refresh).toHaveBeenCalled();
    expect(afterPlacing).not.toHaveBeenCalled();
  });

  it('holds a decision while it is on its way, so that the edit is not drawn or called unplaced meanwhile', async () => {
    let answer = () => undefined as void;
    const gate = new Promise<void>((resolve) => {
      answer = resolve;
    });
    const { result } = mount(async () => {
      await gate;
      return commentList();
    });

    let done: Promise<boolean> = Promise.resolve(false);
    act(() => {
      done = result.current.decisions.accept([first()]);
    });
    await vi.waitFor(() => expect(result.current.decisions.held).toEqual(new Set(['x-1'])));
    expect(result.current.decisions.unsent.size).toBe(0);

    answer();
    await act(() => done);

    expect(result.current.decisions.held.size).toBe(0);
  });

  it('sends a held decision again, and goes on as if it had worked the first time', async () => {
    let answers = 0;
    const { result, backend, afterPlacing } = mount(() => (answers++ === 0 ? refusal(409, 'Not now.') : commentList()), { list: commentList([comment()], [first()]) });
    await act(() => result.current.decisions.accept([first()]));
    expect(afterPlacing).not.toHaveBeenCalled();

    const worked = await act(() => result.current.decisions.resend(first()));

    expect(worked).toBe(true);
    expect(sent(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'accepted' }], [{ proposal_id: 'x-1', decision: 'accepted' }]]);
    expect(result.current.decisions.held.size).toBe(0);
    expect(afterPlacing).toHaveBeenCalledTimes(1);
  });

  it('forgets a held decision that the list already shows, whatever became of the answer', async () => {
    const list = commentList([comment()], [first({ status: 'accepted' })]);
    const { result } = mount(() => refusal(409, 'Not now.'), { list });

    await act(() => result.current.decisions.accept([first()]));

    expect(result.current.decisions.unsent.size).toBe(0);
    expect(result.current.decisions.held.size).toBe(0);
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

    expect(handle.replaceProposal).toHaveBeenCalledTimes(1);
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
    expect(handle.replaceProposal).not.toHaveBeenCalled();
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

  it('does not put the edit back in the article when the server could not be told, but holds the decision', async () => {
    const { result, handle } = mount(() => refusal(409, 'Not now.'), { list: commentList([comment()], [first({ status: 'accepted' })]) });

    await act(() => result.current.decisions.undo([first({ status: 'accepted' })]));

    expect(handle.undo).not.toHaveBeenCalled();
    expect(result.current.decisions.unsent).toEqual(new Map([['x-1', 'Not now.']]));
  });
});
