import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { RAIL_COLLAPSED_KEY, SIDE_PANEL_COLLAPSED_KEY, useRailCollapsed } from './useRailCollapsed';

beforeEach(() => localStorage.clear());
afterEach(() => vi.restoreAllMocks());

describe('whether a panel is folded away', () => {
  it('is open for somebody who never chose', () => {
    const { result } = renderHook(() => useRailCollapsed(RAIL_COLLAPSED_KEY));

    expect(result.current.collapsed).toBe(false);
  });

  it('is remembered by the browser, for every project', () => {
    const first = renderHook(() => useRailCollapsed(RAIL_COLLAPSED_KEY));

    act(() => first.result.current.toggle());
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBe('true');
    first.unmount();

    const later = renderHook(() => useRailCollapsed(RAIL_COLLAPSED_KEY));
    expect(later.result.current.collapsed).toBe(true);

    act(() => later.result.current.toggle());
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBe('false');
    expect(later.result.current.collapsed).toBe(false);
  });

  it('keeps the left panel and the side panel apart, each under its own key', () => {
    const left = renderHook(() => useRailCollapsed(RAIL_COLLAPSED_KEY));
    const right = renderHook(() => useRailCollapsed(SIDE_PANEL_COLLAPSED_KEY));

    act(() => right.result.current.toggle());

    expect(right.result.current.collapsed).toBe(true);
    expect(left.result.current.collapsed).toBe(false);
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('true');
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBeNull();
  });

  it('keeps the key the left panel has always used', () => {
    expect(RAIL_COLLAPSED_KEY).toBe('groundscribe:rail-collapsed');
    localStorage.setItem('groundscribe:rail-collapsed', 'true');

    const { result } = renderHook(() => useRailCollapsed(RAIL_COLLAPSED_KEY));

    expect(result.current.collapsed).toBe(true);
  });

  it('opens a folded panel when asked to, and remembers it', () => {
    localStorage.setItem(SIDE_PANEL_COLLAPSED_KEY, 'true');
    const { result } = renderHook(() => useRailCollapsed(SIDE_PANEL_COLLAPSED_KEY));

    act(() => result.current.expand());

    expect(result.current.collapsed).toBe(false);
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('false');
  });

  it('still folds for this visit when the browser refuses storage', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const { result } = renderHook(() => useRailCollapsed(RAIL_COLLAPSED_KEY));
    expect(result.current.collapsed).toBe(false);

    act(() => result.current.toggle());

    expect(result.current.collapsed).toBe(true);
  });
});
