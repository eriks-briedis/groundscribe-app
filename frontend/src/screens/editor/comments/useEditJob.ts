import { useCallback, useEffect, useRef, useState } from 'react';

import { subscribeToJob, type JobEvent } from '@/api/jobs';

export interface EditProgress {
  done: number;
  total: number;
}

interface EditJob {
  running: boolean;
  progress: EditProgress | null;
  /** The sentence the server gave for a run that stopped. */
  error: string | null;
  /** Follows a job to its end. A job already being followed is let go. */
  follow: (jobId: string) => void;
}

interface Handlers {
  /** Edits arrived or the run moved on: the list has changed since it was read. */
  onChange: () => void;
  onEnd: () => void;
}

const count = (value: unknown): number => (typeof value === 'number' ? value : 0);

/** A frame from a job's stored events carries its fields under `payload`. */
function payloadOf(data: Record<string, unknown>): Record<string, unknown> {
  const payload = data.payload;
  return typeof payload === 'object' && payload !== null ? (payload as Record<string, unknown>) : {};
}

/** A run that writes edits, followed on its stream: how far it is, and how it ended. */
export function useEditJob({ onChange, onEnd }: Handlers): EditJob {
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<EditProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const stop = useRef<(() => void) | null>(null);
  const handlers = useRef({ onChange, onEnd });
  useEffect(() => {
    handlers.current = { onChange, onEnd };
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
        if (event.event === 'edits.progress') {
          const payload = payloadOf(data);
          setProgress({ done: count(payload.done), total: count(payload.total) });
          handlers.current.onChange();
        } else if (event.event === 'edits.proposed' || event.event === 'edits.done') {
          handlers.current.onChange();
        } else if (event.event === 'job.status' && data.terminal === true) {
          release();
          setRunning(false);
          setProgress(null);
          const failed = data.status === 'failed';
          if (failed) setError(typeof data.error_message === 'string' ? data.error_message : 'The run stopped.');
          handlers.current.onEnd();
        }
      });
    },
    [release],
  );

  useEffect(() => release, [release]);

  return { running, progress, error, follow };
}
