import { useEffect, useState } from 'react';

/** Room for the evidence column beside the rail and the article. */
export const WIDE_QUERY = '(min-width: 1280px)';

/** Whether the window is wide enough for the evidence column. Where there is no way to ask, it is assumed to be. */
export function useWideWindow(): boolean {
  const [wide, setWide] = useState(() => window.matchMedia?.(WIDE_QUERY).matches ?? true);

  useEffect(() => {
    const query = window.matchMedia?.(WIDE_QUERY);
    if (!query) return undefined;
    const change = (event: MediaQueryListEvent) => setWide(event.matches);
    query.addEventListener('change', change);
    return () => query.removeEventListener('change', change);
  }, []);

  return wide;
}
