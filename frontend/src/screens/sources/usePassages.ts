import { useCallback, useEffect, useState } from 'react';

import { ApiError } from '@/api/client';
import { listSegments, type Segment } from '@/api/sources';

/** How many passages are asked for at once. */
const PAGE_SIZE = 200;

interface Passages {
  segments: Segment[];
  total: number;
  loading: boolean;
  error: string | null;
  /** Loads the page after the last passage shown; false when there is none. */
  more: (() => void) | null;
  reload: () => void;
}

/**
 * The passages of one revision, a page at a time.
 *
 * With `around` the first page is centred on that passage, so a link to a
 * passage far into a file lands on it without loading what is before it.
 */
export function usePassages(projectId: string, sourceId: string, ordinal: number, around: number | null): Passages {
  const [segments, setSegments] = useState<Segment[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  const load = useCallback(
    async (page: { offset?: number; around?: number }, append: boolean) => {
      setLoading(true);
      setError(null);
      try {
        const answer = await listSegments(projectId, sourceId, ordinal, { limit: PAGE_SIZE, ...page });
        setTotal(answer.total);
        setSegments((shown) => (append ? [...shown, ...answer.segments] : answer.segments));
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.detail : String(failure));
      } finally {
        setLoading(false);
      }
    },
    [projectId, sourceId, ordinal],
  );

  useEffect(() => {
    setSegments([]);
    void load(around === null ? { offset: 0 } : { around }, false);
  }, [load, around, nonce]);

  const last = segments.at(-1);
  const hasMore = last !== undefined && last.ordinal + 1 < total;

  return {
    segments,
    total,
    loading,
    error,
    more: hasMore && !loading && last ? () => void load({ offset: last.ordinal + 1 }, true) : null,
    reload: () => setNonce((value) => value + 1),
  };
}
