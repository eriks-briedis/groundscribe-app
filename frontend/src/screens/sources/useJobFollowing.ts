import { useEffect, useRef } from 'react';

import { getSource, type Source } from '@/api/sources';
import { subscribeToJob, type JobEvent } from '@/api/jobs';

/** The safety net under the event stream: how often the list is read again while something is being read. */
export const POLL_MS = 5000;

const isProcessing = (source: Source) => source.revision.status === 'processing';

/** The reading of a file is over: the backend says so as an event of its own and as the end of the job. */
function isFinished(event: JobEvent): boolean {
  return event.event === 'source.extracted' || (event.event === 'job.status' && event.data.terminal === true);
}

/**
 * Keeps sources that are being read up to date.
 *
 * Each one is followed on its job's stream and fetched again when the reading
 * ends. While any is still being read the whole list is also read every few
 * seconds, so a stream that never arrives, or ends early, cannot leave a file
 * saying "Reading" for good.
 */
export function useJobFollowing(
  projectId: string,
  sources: readonly Source[],
  onSource: (source: Source) => void,
  refresh: () => void,
): void {
  const streams = useRef(new Map<string, () => void>());
  // A job whose end was heard is not followed again while its source is fetched.
  const heard = useRef(new Set<string>());
  const latest = useRef(onSource);
  latest.current = onSource;

  useEffect(() => {
    const wanted = new Map<string, string>();
    for (const source of sources) {
      if (isProcessing(source) && source.revision.job_id) wanted.set(source.revision.job_id, source.id);
    }
    for (const [jobId, stop] of streams.current) {
      if (wanted.has(jobId)) continue;
      stop();
      streams.current.delete(jobId);
    }
    for (const [jobId, sourceId] of wanted) {
      if (streams.current.has(jobId) || heard.current.has(jobId)) continue;
      const stop = subscribeToJob(jobId, (event) => {
        if (!isFinished(event) || heard.current.has(jobId)) return;
        heard.current.add(jobId);
        streams.current.get(jobId)?.();
        streams.current.delete(jobId);
        getSource(projectId, sourceId).then(latest.current, refresh);
      });
      streams.current.set(jobId, stop);
    }
  }, [sources, projectId, refresh]);

  useEffect(
    () => () => {
      for (const stop of streams.current.values()) stop();
      streams.current.clear();
    },
    [],
  );

  const reading = sources.some(isProcessing);
  useEffect(() => {
    if (!reading) return undefined;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [reading, refresh]);
}
