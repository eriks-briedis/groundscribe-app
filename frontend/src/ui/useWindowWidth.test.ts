import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { stubWindowWidth } from '@/test/windowWidth';

import { PHONE_QUERY, useWindowWidth, WIDE_QUERY } from './useWindowWidth';

afterEach(() => vi.unstubAllGlobals());

describe('how much room the window has', () => {
  it('asks for 640 and 1280 pixels', () => {
    stubWindowWidth(1000);

    renderHook(() => useWindowWidth());

    expect(window.matchMedia).toHaveBeenCalledWith(PHONE_QUERY);
    expect(window.matchMedia).toHaveBeenCalledWith(WIDE_QUERY);
    expect([PHONE_QUERY, WIDE_QUERY]).toEqual(['(max-width: 640px)', '(min-width: 1280px)']);
  });

  it.each([
    [390, 'phone'],
    [640, 'phone'],
    [641, 'narrow'],
    [1279, 'narrow'],
    [1280, 'wide'],
  ] as const)('calls %s pixels %s', (width, name) => {
    stubWindowWidth(width);

    const { result } = renderHook(() => useWindowWidth());

    expect(result.current).toBe(name);
  });

  it('follows the window as it is resized', () => {
    const media = stubWindowWidth(1440);
    const { result } = renderHook(() => useWindowWidth());
    expect(result.current).toBe('wide');

    act(() => media.resize(900));
    expect(result.current).toBe('narrow');

    act(() => media.resize(390));
    expect(result.current).toBe('phone');
  });

  it('stops listening when it is gone', () => {
    const media = stubWindowWidth(900);
    const { unmount } = renderHook(() => useWindowWidth());
    expect(media.listeners()).toBe(2);

    unmount();

    expect(media.listeners()).toBe(0);
  });

  it('assumes there is room where the window cannot be asked', () => {
    vi.stubGlobal('matchMedia', undefined);

    const { result } = renderHook(() => useWindowWidth());

    expect(result.current).toBe('wide');
  });
});
