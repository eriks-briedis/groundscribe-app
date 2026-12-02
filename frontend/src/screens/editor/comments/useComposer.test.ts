import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { EditorHandle } from '@/editor';
import { fakeBackend, refusal } from '@/test/backend';
import { ARTICLE } from '@/test/projects';

import { useComposer } from './useComposer';

import { newCommentId } from './commentId';

vi.mock('./commentId');

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const ID = '00000000-0000-4000-8000-000000000001';

/** The part of the editor's handle that comments use, with a selection the test can change. */
function fakeHandle(selected = 'old index') {
  const state = { selected };
  const handle = {
    getSelection: vi.fn(() => ({ anchor: null, text: state.selected, empty: state.selected === '' })),
    addComment: vi.fn(() => true),
    removeAnnotation: vi.fn(() => true),
    focus: vi.fn(),
    focusAfterSelection: vi.fn(),
  };
  return { state, handle, ref: { current: handle as unknown as EditorHandle } };
}

function mount(answer: () => unknown = () => new Response(JSON.stringify({}), { status: 201 }), selected?: string) {
  vi.mocked(newCommentId).mockReturnValue(ID);
  const backend = fakeBackend({ [`/projects/p-1/articles/a-1/comments/${ID}`]: answer });
  const editor = fakeHandle(selected);
  const onAdded = vi.fn(() => Promise.resolve());
  const hook = renderHook(() => useComposer(ARTICLE, editor.ref, onAdded));
  return { ...hook, backend, editor, onAdded };
}

describe('a selection that holds no text', () => {
  it('is refused with a sentence, and nothing is saved, when no mark could be made on it', async () => {
    const { result, editor, backend } = mount(undefined, '\n');
    editor.handle.addComment.mockReturnValue(false);
    act(() => result.current.open());

    await act(() => result.current.submit('Cut it.'));

    expect(result.current.error).toBe('Select some text first.');
    expect(result.current.text).toBe('\n');
    expect(backend.commands).toHaveLength(0);
    expect(editor.handle.removeAnnotation).not.toHaveBeenCalled();
  });
});

describe('opening the composer', () => {
  it('holds the selected text', () => {
    const { result } = mount();

    act(() => result.current.open());

    expect(result.current.text).toBe('old index');
  });

  it('does nothing without a selection', () => {
    const { result } = mount(undefined, '');

    act(() => result.current.open());

    expect(result.current.text).toBeNull();
  });

  it('is closed by Cancel, which gives the editor the focus back', () => {
    const { result, editor } = mount();
    act(() => result.current.open());

    act(() => result.current.cancel());

    expect(result.current.text).toBeNull();
    expect(editor.handle.focus).toHaveBeenCalled();
  });
});

describe('adding the comment', () => {
  it('marks the selection with a fresh id and saves the comment under it, then closes and goes on writing after the text', async () => {
    const { result, backend, editor, onAdded } = mount();
    act(() => result.current.open());

    await act(() => result.current.submit('  Cut it.  '));

    expect(editor.handle.addComment).toHaveBeenCalledWith(ID);
    expect(backend.commands[0]).toMatchObject({ method: 'PUT', path: `/projects/p-1/articles/a-1/comments/${ID}`, body: { body: 'Cut it.', quote: 'old index' } });
    expect(result.current.text).toBeNull();
    expect(editor.handle.focusAfterSelection).toHaveBeenCalled();
    expect(onAdded).toHaveBeenCalled();
  });

  it('keeps only as much of the selection as the server keeps', async () => {
    const { result, backend } = mount(undefined, 'x'.repeat(2500));
    act(() => result.current.open());

    await act(() => result.current.submit('Shorter.'));

    expect((backend.commands[0]?.body as { quote: string }).quote).toHaveLength(2000);
  });

  it('takes the mark out and keeps the composer open with the reason when the server refuses', async () => {
    const { result, editor, onAdded } = mount(() => refusal(409, 'An article can hold 200 comments.'));
    act(() => result.current.open());

    await act(() => result.current.submit('Shorter.'));

    expect(editor.handle.removeAnnotation).toHaveBeenCalledWith('comment', ID);
    expect(result.current.error).toBe('An article can hold 200 comments.');
    expect(result.current.text).toBe('old index');
    expect(result.current.busy).toBe(false);
    expect(onAdded).not.toHaveBeenCalled();
  });

  it('says the server could not be reached when no answer came', async () => {
    const { result } = mount(() => {
      throw new Error('network');
    });
    act(() => result.current.open());

    await act(() => result.current.submit('Shorter.'));

    expect(result.current.error).toMatch(/^The server could not be reached\./);
  });

  it('refuses when the selection is not the text the composer shows, and marks nothing', async () => {
    const { result, editor, backend } = mount();
    act(() => result.current.open());
    editor.state.selected = 'something else';

    await act(() => result.current.submit('Shorter.'));

    expect(result.current.error).toBe('The selection changed. Select the text again and press Comment on selection.');
    expect(editor.handle.addComment).not.toHaveBeenCalled();
    expect(backend.commands).toHaveLength(0);
  });

  it('forgets an earlier failure when it is opened again', async () => {
    const { result, editor } = mount();
    act(() => result.current.open());
    editor.state.selected = '';
    await act(() => result.current.submit('Shorter.'));
    expect(result.current.error).not.toBeNull();

    editor.state.selected = 'old index';
    act(() => result.current.open());

    expect(result.current.error).toBeNull();
  });
});
