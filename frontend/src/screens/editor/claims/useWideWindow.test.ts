import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useWideWindow, WIDE_QUERY } from './useWideWindow';

afterEach(() => vi.unstubAllGlobals());

function stubWindow(matches: boolean) {
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  const query = {
    matches,
    addEventListener: (_: string, listener: (event: MediaQueryListEvent) => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: (event: MediaQueryListEvent) => void) => listeners.delete(listener),
  };
  vi.stubGlobal('matchMedia', vi.fn(() => query));
  return { listeners, change: (now: boolean) => listeners.forEach((listener) => listener({ matches: now } as MediaQueryListEvent)) };
}

describe('whether the window is wide enough for a column', () => {
  it('asks for 1280 pixels', () => {
    stubWindow(true);

    renderHook(() => useWideWindow());

    expect(window.matchMedia).toHaveBeenCalledWith(WIDE_QUERY);
    expect(WIDE_QUERY).toBe('(min-width: 1280px)');
  });

  it('follows the window as it is resized', () => {
    const media = stubWindow(true);
    const { result } = renderHook(() => useWideWindow());
    expect(result.current).toBe(true);

    act(() => media.change(false));

    expect(result.current).toBe(false);
  });

  it('stops listening when it is gone', () => {
    const media = stubWindow(false);
    const { unmount } = renderHook(() => useWideWindow());
    expect(media.listeners.size).toBe(1);

    unmount();

    expect(media.listeners.size).toBe(0);
  });

  it('assumes there is room where the window cannot be asked', () => {
    vi.stubGlobal('matchMedia', undefined);

    const { result } = renderHook(() => useWideWindow());

    expect(result.current).toBe(true);
  });
});
