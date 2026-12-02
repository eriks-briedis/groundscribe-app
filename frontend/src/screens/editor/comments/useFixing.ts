import { useCallback, useEffect, useRef, useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { ApiError } from '@/api/client';
import { fixComments, stopFixing } from '@/api/comments';

import type { DocumentSaving } from '../useDocumentSaving';
import { useFollowedJob, type JobProgress } from '../useFollowedJob';

export interface Fixing {
  running: boolean;
  progress: JobProgress | null;
  /** A request to stop the run is out. */
  stopping: boolean;
  /** A run has ended since this page was opened or the last one started; the list says how it went. */
  finished: boolean;
  /** A sentence for a request that could not be made. A run that stopped is explained by the list. */
  error: string | null;
  /** The server's reason for not starting: edits are being written already, or nothing can be fixed. */
  notice: string | null;
  /** When fixing was asked to slow down until, in milliseconds since the epoch. */
  waitUntil: number | null;
  /** Writes edits for these comments, or for every pending one when `null`. */
  start: (commentIds: readonly string[] | null) => Promise<void>;
  stop: () => Promise<void>;
}

interface Inputs {
  article: ArticleRef;
  saving: DocumentSaving;
  /** The job already running for this article, as the list reports it. */
  runningJobId: string | null;
  refresh: () => Promise<void>;
  refreshSoon: () => void;
  /** The server says there is no model connection. */
  onNoConnection: () => void;
}

/** Writing edits for comments: started from the saved article, followed to its end, stopped on request. */
export function useFixing({ article, saving, runningJobId, refresh, refreshSoon, onNoConnection }: Inputs): Fixing {
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [waitUntil, setWaitUntil] = useState<number | null>(null);
  const [stopping, setStopping] = useState(false);
  const [finished, setFinished] = useState(false);
  const starting = useRef(false);
  const followed = useRef(new Set<string>());

  const job = useFollowedJob({
    progressEvent: 'edits.progress',
    // Edits arrived or the run moved on: the list has changed since it was read.
    onFrame: refreshSoon,
    // How a run that failed ended is the list's sentence, which the server has made fit to show.
    onEnd: () => {
      setStopping(false);
      setFinished(true);
      void refresh();
    },
  });
  const { follow, running } = job;

  // A run started elsewhere, or before this page was opened, is followed to its end like one started here.
  useEffect(() => {
    if (runningJobId === null || followed.current.has(runningJobId)) return;
    followed.current.add(runningJobId);
    follow(runningJobId);
  }, [runningJobId, follow]);

  const start = useCallback(
    async (commentIds: readonly string[] | null) => {
      if (starting.current || running) return;
      starting.current = true;
      setError(null);
      setNotice(null);
      setFinished(false);
      try {
        // The run reads the saved article, so what was typed a moment ago is sent first.
        await saving.saveBeforeLeaving();
        const outcome = await fixComments(article, commentIds);
        if (outcome.status === 'started') {
          setWaitUntil(null);
          followed.current.add(outcome.jobId);
          follow(outcome.jobId);
        } else if (outcome.status === 'no_connection') {
          onNoConnection();
        } else if (outcome.status === 'wait') {
          setWaitUntil(Date.now() + outcome.retryAfter * 1000);
        } else {
          setNotice(outcome.detail);
          // Edits being written already are found in the list, and followed from there.
          if (outcome.status === 'busy') void refresh();
        }
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.detail : 'The edits could not be started.');
      } finally {
        starting.current = false;
      }
    },
    [article, saving, running, follow, onNoConnection, refresh],
  );

  const stop = useCallback(async () => {
    setStopping(true);
    try {
      await stopFixing(article);
    } catch (failure) {
      setStopping(false);
      setError(failure instanceof ApiError ? failure.detail : 'The run could not be stopped. Try again.');
    }
  }, [article]);

  return { running, progress: job.progress, stopping, finished, error, notice, waitUntil, start, stop };
}
