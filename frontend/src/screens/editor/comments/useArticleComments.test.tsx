import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { comment as commentMark, doc, paragraph, text } from '@/editor/testing';
import type { EditorHandle } from '@/editor';
import { fakeBackend, fakeEventSource } from '@/test/backend';
import { claimsState, fakeSaving } from '@/test/claims';
import { comment, commentList, proposal } from '@/test/comments';
import { ARTICLE } from '@/test/projects';

import { useArticleComments } from './useArticleComments';

afterEach(() => vi.unstubAllGlobals());

const document1 = () => doc(paragraph('b1', text('One', commentMark('m-2')), text(' two '), text('three', commentMark('m-1'))));

function mount(list = commentList([comment(), comment({ id: 'm-2', body: 'Second.' })], [proposal()]), placement = { margin: false, anchoredComposer: false }) {
  fakeEventSource();
  fakeBackend({ '/projects/p-1/articles/a-1/comments': () => list });
  const handle = {
    getDocument: vi.fn(() => document1()),
    getSelection: vi.fn(() => ({ anchor: null, text: '', empty: true })),
    scrollToProposal: vi.fn(() => false),
    scrollToAnnotation: vi.fn(() => true),
    focus: vi.fn(),
  };
  const showPanel = vi.fn();
  const claims = claimsState();
  const editor = { current: handle as unknown as EditorHandle };
  const hook = renderHook(() => useArticleComments(ARTICLE, { editor, saving: fakeSaving(), claims, showPanel, placement, drafting: false, reviewing: false, undoDepth: 0 }));
  return { ...hook, handle, showPanel, claims };
}

describe('what it hands the editor', () => {
  it('names each comment with its number in the article and its state, and draws the edit waiting for a decision under the number of its comment', async () => {
    const { result } = mount(commentList([comment({ status: 'proposed' }), comment({ id: 'm-2' })], [proposal()]));
    await waitFor(() => expect(result.current.loaded).toBe(true));

    expect(result.current.forEditor.comments).toEqual([
      { id: 'm-2', number: 1, status: 'pending' },
      { id: 'm-1', number: 2, status: 'proposed' },
    ]);
    expect(result.current.forEditor.proposals).toMatchObject([{ id: 'x-1', number: 2 }]);
  });

  it('draws an edit outside the selections only once it was asked for, and then scrolls to it', async () => {
    const outside = proposal({ id: 'x-9', in_scope: false });
    const { result, handle } = mount(commentList([comment()], [outside]));
    await waitFor(() => expect(result.current.loaded).toBe(true));
    expect(result.current.forEditor.proposals).toEqual([]);

    act(() => result.current.showSuggestion(outside));

    await waitFor(() => expect(result.current.forEditor.proposals).toMatchObject([{ id: 'x-9', number: null }]));
    await waitFor(() => expect(handle.scrollToProposal).toHaveBeenCalledWith('x-9'));
    act(() => result.current.showSuggestion(outside));
    expect(handle.scrollToProposal).toHaveBeenCalledTimes(2);
  });

  it('does not draw an edit that was accepted or set aside', async () => {
    const { result } = mount(commentList([comment()], [proposal({ status: 'accepted' }), proposal({ id: 'x-2', status: 'stale' })]));
    await waitFor(() => expect(result.current.loaded).toBe(true));

    expect(result.current.forEditor.proposals).toEqual([]);
  });
});

describe('the order of the article', () => {
  it('renumbers the comments when the article changes', async () => {
    const { result } = mount(commentList([comment(), comment({ id: 'm-2' })]));
    await waitFor(() => expect(result.current.cards.map(({ comment: { id } }) => id)).toEqual(['m-2', 'm-1']));

    act(() => result.current.documentChanged(doc(paragraph('b1', text('three', commentMark('m-1')), text(' one', commentMark('m-2'))))));

    expect(result.current.cards.map(({ comment: { id }, number }) => [id, number])).toEqual([
      ['m-1', 1],
      ['m-2', 2],
    ]);
  });

  it('keeps the same cards when a change did not move any comment', async () => {
    const { result } = mount(commentList([comment(), comment({ id: 'm-2' })]));
    await waitFor(() => expect(result.current.cards).toHaveLength(2));
    const before = result.current.cards;

    act(() => result.current.documentChanged(document1()));

    expect(result.current.cards).toBe(before);
  });
});

describe('choosing comments', () => {
  it('ticks and unticks, and only a comment that awaits a fix counts for Fix selected', async () => {
    const { result } = mount(commentList([comment(), comment({ id: 'm-2', status: 'applied' })]));
    await waitFor(() => expect(result.current.loaded).toBe(true));

    act(() => {
      result.current.toggleChecked('m-1');
      result.current.toggleChecked('m-2');
    });
    expect([...result.current.checked].sort()).toEqual(['m-1', 'm-2']);
    expect(result.current.pendingIds).toEqual(['m-1']);

    act(() => result.current.toggleChecked('m-2'));
    expect([...result.current.checked]).toEqual(['m-1']);
  });

  it('shows the text of a card in the article, and lets go of it when pressed again', async () => {
    const { result, handle } = mount(commentList([comment()]));
    await waitFor(() => expect(result.current.cards).toHaveLength(1));
    const [card] = result.current.cards;

    act(() => result.current.showInArticle(card as NonNullable<typeof card>));
    expect(result.current.selectedId).toBe('m-1');
    expect(handle.scrollToAnnotation).toHaveBeenCalledWith('comment', 'm-1');
    expect(result.current.forEditor.selectedCommentId).toBe('m-1');

    act(() => result.current.showInArticle(card as NonNullable<typeof card>));
    expect(result.current.selectedId).toBeNull();
  });

  it('opens the panel when a comment is pressed in the article or a new one is asked for', async () => {
    const { result, showPanel } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    act(() => result.current.commentClicked('m-2'));
    expect(result.current.selectedId).toBe('m-2');
    expect(showPanel).toHaveBeenCalledTimes(1);

    act(() => result.current.requestComment());
    expect(showPanel).toHaveBeenCalledTimes(2);
  });

  it('shows the count of edits waiting and of comments, and carries the connection', async () => {
    const { result, claims } = mount();
    await waitFor(() => expect(result.current.loaded).toBe(true));

    expect(result.current.toReview).toHaveLength(1);
    expect(result.current.connection).toBe(claims.connection);
  });
});
