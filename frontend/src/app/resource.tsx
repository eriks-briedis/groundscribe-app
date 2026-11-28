/**
 * Loading one thing from the backend.
 *
 * Nothing is rendered until the answer is known, so a screen in flight cannot
 * be mistaken for an empty one, and a failure is shown in the backend's words.
 */
import { useCallback, useEffect, useState, type ReactNode } from 'react';

import { ApiError } from '@/api/client';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import './resource.css';

export interface Resource<T> {
  data: T | null;
  error: string | null;
  /** The HTTP status of the failure, so a screen can tell "gone" from "try again". */
  errorStatus: number | null;
  loading: boolean;
  reload: () => void;
}

export function useResource<T>(load: () => Promise<T>, keys: readonly unknown[]): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);

  // `load` is rebuilt on every render by callers that close over an id; the keys
  // are what actually identifies the request, so they drive the effect.
  const run = useCallback(load, keys);

  useEffect(() => {
    let live = true;
    setLoading(true);
    run()
      .then((value) => {
        if (!live) return;
        setData(value);
        setError(null);
        setErrorStatus(null);
      })
      .catch((problem: unknown) => {
        if (!live) return;
        setError(problem instanceof ApiError ? problem.detail : String(problem));
        setErrorStatus(problem instanceof ApiError ? problem.status : null);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [run, nonce]);

  return { data, error, errorStatus, loading, reload: () => setNonce((value) => value + 1) };
}

/** Render `children` once there is something to render, and say so until then. */
export function Loaded<T>({
  resource,
  children,
}: {
  resource: Resource<T>;
  children: (value: T) => ReactNode;
}) {
  if (resource.error !== null) {
    return (
      <div role="alert" className="failure">
        <p>{resource.error}</p>
        <Button onClick={resource.reload}>Try again</Button>
      </div>
    );
  }
  if (resource.data === null) {
    return <Spinner label="Loading" showLabel />;
  }
  return <>{children(resource.data)}</>;
}
