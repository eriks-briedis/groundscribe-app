import { useCallback, useEffect, useRef, useState } from 'react';

import { subscribeToJob, type JobEvent } from '@/api/jobs';

export interface CheckProgress {
  done: number;
  total: number;
}

/** What a check that overlapped the writer's edits left out. */
export interface DiscardNotice {
  revision: number;
  discarded: number;
}

interface CheckJob {
  running: boolean;
  progress: CheckProgress | null;
  /** The sentence the server gave for a check that stopped. */
  error: string | null;
  notice: DiscardNotice | null;
  dismissNotice: () => void;
  /** Follows a job to its end. A job already being followed is let go. */
  follow: (jobId: string) => void;
  /** A check that could not be started. */
  fail: (message: string) => void;
}

interface Handlers {
  /** Progress arrived: the claims have changed since they were read. */
  onProgress: () => void;
  /** The job is over, and whether it failed. */
  onEnd: (failed: boolean) => void;
}

const count = (value: unknown): number => (typeof value === 'number' ? value : 0);

/** A frame from a job's stored events carries its fields under `payload`. */
function payloadOf(data: Record<string, unknown>): Record<string, unknown> {
  const payload = data.payload;
  return typeof payload === 'object' && payload !== null ? (payload as Record<string, unknown>) : {};
}

/** A check job, followed on its stream: how far it is, what it overlapped, how it ended. */
export function useCheckJob({ onProgress, onEnd }: Handlers): CheckJob {
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<CheckProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<DiscardNotice | null>(null);
  const stop = useRef<(() => void) | null>(null);
  const handlers = useRef({ onProgress, onEnd });
  useEffect(() => {
    handlers.current = { onProgress, onEnd };
  });

  const release = useCallback(() => {
    stop.current?.();
    stop.current = null;
  }, []);

  const follow = useCallback(
    (jobId: string) => {
      release();
      setRunning(true);
      setProgress(null);
      setError(null);
      stop.current = subscribeToJob(jobId, (event: JobEvent) => {
        const { data } = event;
        if (event.event === 'claims.progress') {
          const payload = payloadOf(data);
          setProgress({ done: count(payload.done), total: count(payload.total) });
          handlers.current.onProgress();
        } else if (event.event === 'claims.checked') {
          const payload = payloadOf(data);
          const discarded = count(payload.discarded);
          setNotice(discarded > 0 && payload.note !== 'no_sources' ? { revision: count(payload.revision_ordinal), discarded } : null);
        } else if (event.event === 'job.status' && data.terminal === true) {
          release();
          setRunning(false);
          setProgress(null);
          const failed = data.status === 'failed';
          if (failed) setError(typeof data.error_message === 'string' ? data.error_message : 'The check stopped.');
          handlers.current.onEnd(failed);
        }
      });
    },
    [release],
  );

  useEffect(() => release, [release]);

  return { running, progress, error, notice, dismissNotice: () => setNotice(null), follow, fail: setError };
}
