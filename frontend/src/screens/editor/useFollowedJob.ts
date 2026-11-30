/** Following one background job on its event stream: that it runs, how far it is, and how it ended. */
import { useCallback, useEffect, useRef, useState } from 'react';

import { subscribeToJob, type JobEvent } from '@/api/jobs';

export interface JobProgress {
  done: number;
  total: number;
}

/** A frame of the job's own, with the fields the server stored for it. */
export interface JobFrame {
  event: string;
  payload: Record<string, unknown>;
}

/** How the job ended. `message` is the server's sentence for it, when it gave one. */
export interface JobEnd {
  status: string;
  message: string | null;
}

interface Handlers {
  /** The name of the frame that carries `done` and `total`. Without it the job reports no progress. */
  progressEvent?: string;
  /** Every frame of the job except its status, after the progress it carries has been taken in. */
  onFrame?: (frame: JobFrame) => void;
  /** The job is over. Told once for each job followed, and not at all for one that was let go. */
  onEnd: (end: JobEnd) => void;
}

export interface FollowedJob {
  running: boolean;
  /** The job followed last, which is the one running if any is; `null` before the first. */
  jobId: string | null;
  progress: JobProgress | null;
  /** Follows a job to its end. A job already being followed is let go. */
  follow: (jobId: string) => void;
  /** Lets the job go. The job itself is not touched. */
  release: () => void;
}

const count = (value: unknown): number => (typeof value === 'number' ? value : 0);

/** A frame from a job's stored events carries its fields under `payload`. */
function payloadOf(event: JobEvent): Record<string, unknown> {
  const { payload } = event.data;
  return typeof payload === 'object' && payload !== null ? (payload as Record<string, unknown>) : {};
}

export function useFollowedJob({ progressEvent, onFrame, onEnd }: Handlers): FollowedJob {
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<JobProgress | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const stop = useRef<(() => void) | null>(null);
  const handlers = useRef({ progressEvent, onFrame, onEnd });
  useEffect(() => {
    handlers.current = { progressEvent, onFrame, onEnd };
  });

  const release = useCallback(() => {
    stop.current?.();
    stop.current = null;
    setRunning(false);
    setProgress(null);
  }, []);

  const follow = useCallback(
    (id: string) => {
      release();
      setRunning(true);
      setJobId(id);
      let open = true;
      const unsubscribe = subscribeToJob(id, (event: JobEvent) => {
        // Frames that were already on their way when the job was let go are not for anyone.
        if (!open) return;
        if (event.event === 'job.status') {
          if (event.data.terminal !== true) return;
          release();
          const { status, error_message: message } = event.data;
          handlers.current.onEnd({ status: typeof status === 'string' ? status : '', message: typeof message === 'string' ? message : null });
          return;
        }
        const payload = payloadOf(event);
        if (event.event === handlers.current.progressEvent) setProgress({ done: count(payload.done), total: count(payload.total) });
        handlers.current.onFrame?.({ event: event.event, payload });
      });
      stop.current = () => {
        open = false;
        unsubscribe();
      };
    },
    [release],
  );

  useEffect(() => release, [release]);

  return { running, jobId, progress, follow, release };
}
