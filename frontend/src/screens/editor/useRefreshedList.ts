import { useCallback, useEffect, useRef, useState } from 'react';

/** Saves and progress come in bursts; one read after the burst is enough. */
export const REFRESH_DELAY_MS = 300;

export interface RefreshedList<List> {
  /** The list as the server has it, or `null` until the first read. */
  list: List | null;
  /** The newest read did not succeed. The list, if there is one, is the last that was right. */
  failed: boolean;
  /** Reads the list now. */
  refresh: () => Promise<void>;
  /** Reads the list once things have been quiet for a moment. */
  refreshSoon: () => void;
  /** Takes a list the server has just answered with, in place of reading it again. */
  adopt: (list: List) => void;
}

/** A list the server keeps, read again whenever something may have changed it. `load` must keep its identity while the list is the same. */
export function useRefreshedList<List>(load: () => Promise<List>): RefreshedList<List> {
  const [list, setList] = useState<List | null>(null);
  const [failed, setFailed] = useState(false);
  const asked = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    const mine = (asked.current += 1);
    setFailed(false);
    try {
      const read = await load();
      // An older answer must not replace a newer one.
      if (mine === asked.current) setList(read);
    } catch {
      // The list on screen is still the last one that was right, and the next read tries again.
      if (mine === asked.current) setFailed(true);
    }
  }, [load]);

  const refreshSoon = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => void refresh(), REFRESH_DELAY_MS);
  }, [refresh]);

  const adopt = useCallback((answered: List) => {
    // A read that began before this answer would bring back what it has since changed.
    asked.current += 1;
    setList(answered);
  }, []);

  useEffect(() => {
    void refresh();
    return () => {
      if (timer.current !== null) clearTimeout(timer.current);
    };
  }, [refresh]);

  return { list, failed, refresh, refreshSoon, adopt };
}
