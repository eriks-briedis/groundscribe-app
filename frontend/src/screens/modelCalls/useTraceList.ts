import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import { listTraces, type OperationSummary, type TraceScope } from '@/api/traces';

export interface TraceList {
  operations: readonly OperationSummary[];
  /** There is another page after the ones shown. */
  more: boolean;
  /** The first page is on its way. */
  loading: boolean;
  /** The first page could not be read. */
  error: string | null;
  loadingMore: boolean;
  /** The next page could not be read; the ones shown stay. */
  moreError: string | null;
  /** How many operations were shown before the last page was added, so that the keyboard can go to the first new one. */
  firstNew: number | null;
  loadMore: () => void;
  reload: () => void;
}

const sentence = (failure: unknown) => (failure instanceof ApiError ? failure.detail : String(failure));

/** The operations of a scope, newest first, a page at a time; kept to one job when `jobId` is given. */
export function useTraceList(scope: TraceScope, jobId: string | null): TraceList {
  const [operations, setOperations] = useState<readonly OperationSummary[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const [firstNew, setFirstNew] = useState<number | null>(null);
  const [nonce, setNonce] = useState(0);
  const current = useRef(0);
  const projectId = scope.kind === 'project' ? scope.projectId : null;
  const inScope = useMemo<TraceScope>(() => (projectId === null ? { kind: 'account' } : { kind: 'project', projectId }), [projectId]);

  useEffect(() => {
    const request = ++current.current;
    const query = jobId === null ? {} : { jobId };
    setLoading(true);
    setError(null);
    setLoadingMore(false);
    setMoreError(null);
    setFirstNew(null);
    listTraces(inScope, query).then(
      (page) => {
        if (request !== current.current) return;
        setOperations(page.operations);
        setNext(page.next);
        setLoading(false);
      },
      (failure: unknown) => {
        if (request !== current.current) return;
        setError(sentence(failure));
        setLoading(false);
      },
    );
    return () => {
      current.current++;
    };
  }, [inScope, jobId, nonce]);

  const loadMore = useCallback(() => {
    if (next === null || loadingMore) return;
    const request = current.current;
    setLoadingMore(true);
    setMoreError(null);
    listTraces(inScope, jobId === null ? { before: next } : { before: next, jobId }).then(
      (page) => {
        if (request !== current.current) return;
        setFirstNew(operations.length);
        setOperations([...operations, ...page.operations]);
        setNext(page.next);
        setLoadingMore(false);
      },
      (failure: unknown) => {
        if (request !== current.current) return;
        setMoreError(sentence(failure));
        setLoadingMore(false);
      },
    );
  }, [next, loadingMore, operations, inScope, jobId]);

  return {
    operations,
    more: next !== null,
    loading,
    error,
    loadingMore,
    moreError,
    firstNew,
    loadMore,
    reload: () => setNonce((value) => value + 1),
  };
}
