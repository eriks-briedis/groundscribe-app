import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useSidePanel } from './useSidePanel';

describe('useSidePanel', () => {
  it('starts on the evidence, with the comments not asked for', () => {
    const { result } = renderHook(() => useSidePanel(null));

    expect(result.current).toMatchObject({ tab: 'evidence', commentsOpen: false });
  });

  it('shows the comments when asked, and the evidence when a claim is chosen', () => {
    const { result, rerender } = renderHook(({ claim }: { claim: string | null }) => useSidePanel(claim), { initialProps: { claim: null as string | null } });

    act(() => result.current.showComments());
    expect(result.current).toMatchObject({ tab: 'comments', commentsOpen: true });

    rerender({ claim: 'c-1' });
    expect(result.current).toMatchObject({ tab: 'evidence', commentsOpen: false });
  });

  it('lets the writer choose a tab, and close the comments where they are a dialog', () => {
    const { result } = renderHook(() => useSidePanel(null));

    act(() => result.current.setTab('comments'));
    expect(result.current.tab).toBe('comments');
    act(() => result.current.showComments());
    act(() => result.current.closeComments());
    expect(result.current.commentsOpen).toBe(false);
  });
});
