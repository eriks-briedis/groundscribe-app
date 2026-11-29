import { useCallback, useEffect, useState } from 'react';

import { ApiError } from '@/api/client';
import { listSegments, type Segment } from '@/api/sources';

/** How many passages are asked for at once. */
const PAGE_SIZE = 200;

/** How a page joins the passages already shown. */
type Placement = (shown: Segment[], page: Segment[]) => Segment[];

const replacing: Placement = (_, page) => page;
const appending: Placement = (shown, page) => [...shown, ...page];
const prepending: Placement = (shown, page) => [...page, ...shown];

interface Passages {
  segments: Segment[];
  total: number;
  loading: boolean;
  error: string | null;
  /** Loads the page after the last passage shown; `null` when there is none. */
  more: (() => void) | null;
  /** Loads the page before the first passage shown; `null` when it is the first of the file. */
  earlier: (() => void) | null;
  reload: () => void;
}

/**
 * The passages of one revision, a page at a time.
 *
 * With `around` the first page is centred on that passage, so a link to a
 * passage far into a file lands on it without loading what is before it;
 * `earlier` then reads the pages before it, nearest first.
 */
export function usePassages(projectId: string, sourceId: string, ordinal: number, around: number | null): Passages {
  const [segments, setSegments] = useState<Segment[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  const load = useCallback(
    async (page: { offset?: number; limit?: number; around?: number }, place: Placement) => {
      setLoading(true);
      setError(null);
      try {
        const answer = await listSegments(projectId, sourceId, ordinal, { limit: PAGE_SIZE, ...page });
        setTotal(answer.total);
        setSegments((shown) => place(shown, answer.segments));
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
    void load(around === null ? { offset: 0 } : { around }, replacing);
  }, [load, around, nonce]);

  const first = segments.at(0);
  const last = segments.at(-1);
  const hasMore = last !== undefined && last.ordinal + 1 < total;
  const hasEarlier = first !== undefined && first.ordinal > 0;
  const earlierStart = first === undefined ? 0 : Math.max(0, first.ordinal - PAGE_SIZE);

  return {
    segments,
    total,
    loading,
    error,
    more: hasMore && !loading && last ? () => void load({ offset: last.ordinal + 1 }, appending) : null,
    earlier: hasEarlier && !loading ? () => void load({ offset: earlierStart, limit: first.ordinal - earlierStart }, prepending) : null,
    reload: () => setNonce((value) => value + 1),
  };
}
