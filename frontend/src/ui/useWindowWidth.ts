import { useEffect, useState } from 'react';

/** A phone held upright: one column, and everything beside the article opens over it. */
export const PHONE_QUERY = '(max-width: 640px)';

/** Room for the evidence column beside the rail and the article. */
export const WIDE_QUERY = '(min-width: 1280px)';

/**
 * - `phone`: no rail and a compact header; the panels open as sheets.
 * - `narrow`: the rail and a compact header; comments and evidence open as dialogs.
 * - `wide`: the full header, the rail and the column for evidence and comments.
 */
export type WindowWidth = 'phone' | 'narrow' | 'wide';

function useMediaQuery(query: string, fallback: boolean): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia?.(query).matches ?? fallback);

  useEffect(() => {
    const list = window.matchMedia?.(query);
    if (!list) return undefined;
    const change = (event: MediaQueryListEvent) => setMatches(event.matches);
    list.addEventListener('change', change);
    return () => list.removeEventListener('change', change);
  }, [query]);

  return matches;
}

/**
 * How much room the window has, kept current as it is resized.
 *
 * The one place JavaScript asks; layout that only moves things about uses CSS media queries with the
 * same two widths. Where there is no way to ask, the window is assumed to be wide.
 */
export function useWindowWidth(): WindowWidth {
  const phone = useMediaQuery(PHONE_QUERY, false);
  const wide = useMediaQuery(WIDE_QUERY, true);
  if (phone) return 'phone';
  return wide ? 'wide' : 'narrow';
}
