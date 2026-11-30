import { useCallback, useState } from 'react';

import { useFollowedJob, type JobEnd, type JobProgress } from '../useFollowedJob';

export type CheckProgress = JobProgress;

/** What a check left out because the article or its sources changed while it ran. */
export interface DiscardNotice {
  discarded: number;
}

interface CheckJob {
  running: boolean;
  progress: CheckProgress | null;
  /** The sentence the server gave for a check that stopped. */
  error: string | null;
  notice: DiscardNotice | null;
  /** The job followed last, which is the one running if any does; `null` before the first. */
  jobId: string | null;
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

/** A check job, followed on its stream: how far it is, what it overlapped, how it ended. */
export function useCheckJob({ onProgress, onEnd }: Handlers): CheckJob {
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<DiscardNotice | null>(null);

  const job = useFollowedJob({
    progressEvent: 'claims.progress',
    onFrame: ({ event, payload }) => {
      if (event === 'claims.progress') onProgress();
      else if (event === 'claims.checked') {
        const discarded = typeof payload.discarded === 'number' ? payload.discarded : 0;
        setNotice(discarded > 0 && payload.note !== 'no_sources' ? { discarded } : null);
      }
    },
    onEnd: ({ status, message }: JobEnd) => {
      const failed = status === 'failed';
      if (failed) setError(message ?? 'The check stopped.');
      onEnd(failed);
    },
  });
  const { follow: followJob } = job;

  const follow = useCallback(
    (jobId: string) => {
      setError(null);
      followJob(jobId);
    },
    [followJob],
  );

  return { running: job.running, progress: job.progress, error, notice, jobId: job.jobId, follow, fail: setError };
}
