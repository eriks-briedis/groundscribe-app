import { vi } from 'vitest';

import { PHONE_QUERY, WIDE_QUERY } from '@/ui/useWindowWidth';

type Listener = (event: MediaQueryListEvent) => void;

/** A window of the given width: each query answers for itself, and a resize tells the listeners of the queries it flips. */
export function stubWindowWidth(width: number) {
  const queries = new Map<string, { matches: (width: number) => boolean; listeners: Set<Listener> }>([
    [PHONE_QUERY, { matches: (at) => at <= 640, listeners: new Set() }],
    [WIDE_QUERY, { matches: (at) => at >= 1280, listeners: new Set() }],
  ]);
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => {
      const known = queries.get(query);
      return {
        matches: known?.matches(width) ?? false,
        addEventListener: (_: string, listener: Listener) => known?.listeners.add(listener),
        removeEventListener: (_: string, listener: Listener) => known?.listeners.delete(listener),
      };
    }),
  );
  return {
    listeners: () => [...queries.values()].reduce((sum, query) => sum + query.listeners.size, 0),
    resize: (next: number) => {
      for (const query of queries.values()) query.listeners.forEach((listener) => listener({ matches: query.matches(next) } as MediaQueryListEvent));
    },
  };
}
