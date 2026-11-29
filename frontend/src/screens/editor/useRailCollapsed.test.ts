import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { RAIL_COLLAPSED_KEY, useRailCollapsed } from './useRailCollapsed';

beforeEach(() => localStorage.clear());
afterEach(() => vi.restoreAllMocks());

describe('whether the left panel is folded away', () => {
  it('is open for somebody who never chose', () => {
    const { result } = renderHook(() => useRailCollapsed());

    expect(result.current.collapsed).toBe(false);
  });

  it('is remembered by the browser, for every project', () => {
    const first = renderHook(() => useRailCollapsed());

    act(() => first.result.current.toggle());
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBe('true');
    first.unmount();

    const later = renderHook(() => useRailCollapsed());
    expect(later.result.current.collapsed).toBe(true);

    act(() => later.result.current.toggle());
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBe('false');
    expect(later.result.current.collapsed).toBe(false);
  });

  it('still folds for this visit when the browser refuses storage', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const { result } = renderHook(() => useRailCollapsed());
    expect(result.current.collapsed).toBe(false);

    act(() => result.current.toggle());

    expect(result.current.collapsed).toBe(true);
  });
});
