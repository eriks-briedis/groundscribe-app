/** Revising the whole article: started from the saved text, followed while the model writes, stopped on request. */
import { useCallback, useEffect, useRef, useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { ApiError } from '@/api/client';
import { getRevisionState, startRevision, stopRevision, type LastRevision, type WaitingRevision } from '@/api/revision';

import type { DocumentSaving } from '../useDocumentSaving';
import { useFollowedJob } from '../useFollowedJob';
import { useRefreshedList } from '../useRefreshedList';
import { useStreamedText } from '../useStreamedText';

export interface RevisionRun {
  /** The first look at where revising stands has been made. */
  loaded: boolean;
  running: boolean;
  /** The run that is going, or the one that ran last since this page was opened; `null` before the first. */
  jobId: string | null;
  /** The article as the model has written it so far. */
  text: string;
  words: number;
  /** A request to stop the run is out. */
  stopping: boolean;
  /** The finished revision that waits for the writer, or `null`. */
  waiting: WaitingRevision | null;
  /** How the newest run that ended went. */
  last: LastRevision | null;
  /** A sentence for a request that could not be made. A run that stopped is explained by `last`. */
  error: string | null;
  /** The server's reason for not starting: something else is being written, or there is nothing to revise. */
  notice: string | null;
  /** When revising was asked to slow down until, in milliseconds since the epoch. */
  waitUntil: number | null;
  /** Revises for these notes, or for every note that waits when `null`. */
  start: (commentIds: readonly string[] | null) => Promise<void>;
  stop: () => Promise<void>;
  /** Reads where revising stands again. */
  refresh: () => Promise<void>;
}

interface Inputs {
  article: ArticleRef;
  saving: DocumentSaving;
  /** The server says there is no model connection. */
  onNoConnection: () => void;
  /** A run ended: the notes have a new state to read. */
  onEnded: () => void;
}

export function useRevisionRun({ article, saving, onNoConnection, onEnded }: Inputs): RevisionRun {
  const { list: state, refresh } = useRefreshedList(useCallback(() => getRevisionState(article), [article]));
  const streamed = useStreamedText();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [waitUntil, setWaitUntil] = useState<number | null>(null);
  const [stopping, setStopping] = useState(false);
  const starting = useRef(false);
  const followed = useRef(new Set<string>());
  const { add, reset } = streamed;

  const job = useFollowedJob({
    onFrame: ({ event, payload }) => {
      if (event === 'revision.delta' && typeof payload.text === 'string') add(payload.text);
    },
    // How a run that failed ended is the sentence the server keeps for it, which it has made fit to show.
    onEnd: () => {
      setStopping(false);
      reset();
      void refresh();
      onEnded();
    },
  });
  const { follow, running } = job;

  // A run started elsewhere, or before this page was opened, is followed to its end like one started here.
  const runningJobId = state?.running_job_id ?? null;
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
      try {
        // The revision reads the saved article, so what was typed a moment ago is sent first.
        await saving.saveBeforeLeaving();
        const outcome = await startRevision(article, commentIds);
        if (outcome.status === 'started') {
          setWaitUntil(null);
          reset();
          followed.current.add(outcome.jobId);
          follow(outcome.jobId);
        } else if (outcome.status === 'no_connection') {
          onNoConnection();
        } else if (outcome.status === 'wait') {
          setWaitUntil(Date.now() + outcome.retryAfter * 1000);
        } else {
          setNotice(outcome.detail);
          // Something already being written is found in the state, and followed from there.
          if (outcome.status === 'busy') void refresh();
        }
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.detail : 'The revision could not be started.');
      } finally {
        starting.current = false;
      }
    },
    [article, saving, running, follow, reset, onNoConnection, refresh],
  );

  const stop = useCallback(async () => {
    setStopping(true);
    try {
      await stopRevision(article);
    } catch (failure) {
      setStopping(false);
      setError(failure instanceof ApiError ? failure.detail : 'The revision could not be stopped. Try again.');
    }
  }, [article]);

  return {
    loaded: state !== null,
    running,
    jobId: job.jobId,
    text: streamed.text,
    words: streamed.words,
    stopping,
    waiting: state?.waiting ?? null,
    last: state?.last ?? null,
    error,
    notice,
    waitUntil,
    start,
    stop,
    refresh,
  };
}
