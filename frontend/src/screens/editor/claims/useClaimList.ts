import { useCallback, useEffect, useRef, useState } from 'react';

import { listClaims, type ProjectClaims } from '@/api/claims';

/** Saves and progress come in bursts; one read after the burst is enough. */
export const REFRESH_DELAY_MS = 300;

interface ClaimList {
  /** The list as the server has it, or `null` until the first read. */
  list: ProjectClaims | null;
  /** The newest read did not succeed. The list, if there is one, is the last that was right. */
  failed: boolean;
  /** Reads the list now. */
  refresh: () => Promise<void>;
  /** Reads the list once things have been quiet for a moment. */
  refreshSoon: () => void;
}

/** The project's claims, read again whenever something may have changed them. */
export function useClaimList(projectId: string): ClaimList {
  const [list, setList] = useState<ProjectClaims | null>(null);
  const [failed, setFailed] = useState(false);
  const asked = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    const mine = (asked.current += 1);
    setFailed(false);
    try {
      const read = await listClaims(projectId);
      // An older answer must not replace a newer one.
      if (mine === asked.current) setList(read);
    } catch {
      // The list on screen is still the last one that was right, and the next read tries again.
      if (mine === asked.current) setFailed(true);
    }
  }, [projectId]);

  const refreshSoon = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => void refresh(), REFRESH_DELAY_MS);
  }, [refresh]);

  useEffect(() => {
    void refresh();
    return () => {
      if (timer.current !== null) clearTimeout(timer.current);
    };
  }, [refresh]);

  return { list, failed, refresh, refreshSoon };
}
