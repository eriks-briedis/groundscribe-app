import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { REFRESH_DELAY_MS, useRefreshedList } from './useRefreshedList';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

describe('useRefreshedList', () => {
  it('reads the list when it is first shown, and again on request', async () => {
    const load = vi.fn().mockResolvedValueOnce(['a']).mockResolvedValueOnce(['a', 'b']);
    const { result } = renderHook(() => useRefreshedList(load));
    await waitFor(() => expect(result.current.list).toEqual(['a']));

    await act(() => result.current.refresh());

    expect(result.current.list).toEqual(['a', 'b']);
  });

  it('reads once after a burst of reasons to', async () => {
    const load = vi.fn().mockResolvedValue(['a']);
    const { result } = renderHook(() => useRefreshedList(load));
    await waitFor(() => expect(load).toHaveBeenCalledTimes(1));

    act(() => {
      result.current.refreshSoon();
      result.current.refreshSoon();
    });
    await act(async () => void (await vi.advanceTimersByTimeAsync(REFRESH_DELAY_MS)));

    expect(load).toHaveBeenCalledTimes(2);
  });

  it('keeps the list it has when a read fails, and says so', async () => {
    const load = vi.fn().mockResolvedValueOnce(['a']).mockRejectedValueOnce(new Error('down'));
    const { result } = renderHook(() => useRefreshedList(load));
    await waitFor(() => expect(result.current.list).toEqual(['a']));

    await act(() => result.current.refresh());

    expect(result.current.list).toEqual(['a']);
    expect(result.current.failed).toBe(true);
  });

  it('takes the list the server has just answered with, which a read that began earlier does not undo', async () => {
    let release: (list: string[]) => void = () => undefined;
    const load = vi.fn().mockResolvedValueOnce(['first']).mockReturnValueOnce(new Promise<string[]>((resolve) => (release = resolve)));
    const { result } = renderHook(() => useRefreshedList(load));
    await waitFor(() => expect(result.current.list).toEqual(['first']));

    let reading: Promise<void> = Promise.resolve();
    act(() => void (reading = result.current.refresh()));
    act(() => result.current.adopt(['answered']));
    await act(async () => {
      release(['older']);
      await reading;
    });

    expect(result.current.list).toEqual(['answered']);
  });
});
