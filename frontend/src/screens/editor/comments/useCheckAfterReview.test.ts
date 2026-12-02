import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { ArticleClaimsState } from '../claims/useArticleClaims';

import { CHECK_DELAY_MS, useCheckAfterReview } from './useCheckAfterReview';

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

function mount({ canCheck = true, running = false, nothingWaiting = true } = {}) {
  const checkNow = vi.fn(() => Promise.resolve());
  const hook = renderHook(
    (props: { running: boolean; nothingWaiting: boolean }) =>
      useCheckAfterReview({ canCheck, checkNow, check: { running: props.running } } as unknown as ArticleClaimsState, props.nothingWaiting),
    { initialProps: { running, nothingWaiting } },
  );
  return { ...hook, checkNow };
}

describe('the check after accepted edits', () => {
  it('starts as soon as no edit is waiting for a decision', () => {
    const { result, checkNow } = mount();

    act(() => result.current());

    expect(checkNow).toHaveBeenCalledTimes(1);
  });

  it('waits while edits are waiting, and starts when the last of them is decided', () => {
    const { result, checkNow, rerender } = mount({ nothingWaiting: false });
    act(() => result.current());
    expect(checkNow).not.toHaveBeenCalled();

    rerender({ running: false, nothingWaiting: true });

    expect(checkNow).toHaveBeenCalledTimes(1);
  });

  it('starts by itself 20 seconds after the last accepted edit, however many are still waiting', () => {
    const { result, checkNow } = mount({ nothingWaiting: false });
    act(() => result.current());
    act(() => void vi.advanceTimersByTime(CHECK_DELAY_MS - 1000));
    act(() => result.current());

    act(() => void vi.advanceTimersByTime(CHECK_DELAY_MS - 1));
    expect(checkNow).not.toHaveBeenCalled();
    act(() => void vi.advanceTimersByTime(1));

    expect(checkNow).toHaveBeenCalledTimes(1);
  });

  it('makes one check for several accepted edits', () => {
    const { result, checkNow, rerender } = mount({ nothingWaiting: false });
    act(() => result.current());
    act(() => result.current());
    act(() => result.current());

    rerender({ running: false, nothingWaiting: true });
    act(() => void vi.advanceTimersByTime(CHECK_DELAY_MS * 2));

    expect(checkNow).toHaveBeenCalledTimes(1);
  });

  it('is not dropped when a check is running, and is made when that one has ended', () => {
    const { result, checkNow, rerender } = mount({ running: true });

    act(() => result.current());
    expect(checkNow).not.toHaveBeenCalled();
    rerender({ running: false, nothingWaiting: true });

    expect(checkNow).toHaveBeenCalledTimes(1);
  });

  it('asks for nothing where claims cannot be checked', () => {
    const { result, checkNow } = mount({ canCheck: false });

    act(() => result.current());
    act(() => void vi.advanceTimersByTime(CHECK_DELAY_MS));

    expect(checkNow).not.toHaveBeenCalled();
  });

  it('asks for nothing when no edit was accepted', () => {
    const { checkNow } = mount();

    expect(checkNow).not.toHaveBeenCalled();
  });
});
