import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { EditorHandle } from '@/editor';
import { fakeBackend, noContent, refusal } from '@/test/backend';
import { comment } from '@/test/comments';
import { ARTICLE } from '@/test/projects';

import { useAction } from '../claims/useAction';

import { useCommentActions } from './useCommentActions';

afterEach(() => vi.unstubAllGlobals());

function mount(answer: () => unknown) {
  const backend = fakeBackend({ '/projects/p-1/articles/a-1/comments/m-1': answer });
  const handle = { removeAnnotation: vi.fn(() => true) };
  const refresh = vi.fn(() => Promise.resolve());
  const hook = renderHook(() => {
    const action = useAction();
    return { action, ...useCommentActions({ article: ARTICLE, editor: { current: handle as unknown as EditorHandle }, refresh, action }) };
  });
  return { ...hook, backend, handle, refresh };
}

describe('editing a comment', () => {
  it('sends the new words and the old quote, then reads the list again', async () => {
    const { result, backend, refresh } = mount(() => comment());

    await act(() => result.current.edit(comment(), '  Lead with the failure.  '));

    expect(backend.commands[0]).toMatchObject({
      method: 'PUT',
      body: { body: 'Lead with the failure.', quote: 'We moved the retrieval suite to the new index.' },
    });
    expect(refresh).toHaveBeenCalled();
  });

  it('says why when the server refuses, for instance for a comment that is applied', async () => {
    const { result } = mount(() => refusal(409, 'An applied comment cannot be edited.'));

    const worked = await act(() => result.current.edit(comment(), 'New words.'));

    expect(worked).toBe(false);
    expect(result.current.action.error).toBe('An applied comment cannot be edited.');
  });
});

describe('deleting a comment', () => {
  it('lets the server go first, then takes the mark out of the article and reads the list again', async () => {
    const { result, backend, handle, refresh } = mount(() => noContent());

    await act(() => result.current.remove('m-1'));

    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1/articles/a-1/comments/m-1' });
    expect(handle.removeAnnotation).toHaveBeenCalledWith('comment', 'm-1');
    expect(refresh).toHaveBeenCalled();
  });

  it('leaves the mark where it is when the server refuses', async () => {
    const { result, handle } = mount(() => refusal(500, 'Broken.'));

    await act(() => result.current.remove('m-1'));

    expect(handle.removeAnnotation).not.toHaveBeenCalled();
    expect(result.current.action.error).toBe('Broken.');
  });
});
