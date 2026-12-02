/** The review of the article: started from the saved text, followed while the model reads, stopped on request. */
import { useCallback, useEffect, useRef, useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { ApiError } from '@/api/client';
import { getReview, startReview, stopReview, type Review } from '@/api/review';

import type { DocumentSaving } from '../useDocumentSaving';
import { useFollowedJob } from '../useFollowedJob';
import { useRefreshedList } from '../useRefreshedList';

export interface ReviewRun {
  running: boolean;
  /** The review that is going, or the one that ran last since this page was opened; `null` before the first. */
  jobId: string | null;
  /** A request to stop the review is out. */
  stopping: boolean;
  /** The writer's line for the editor, as the server keeps it. */
  brief: string;
  /** The latest review that finished, or `null`. */
  review: Review | null;
  /**
   * The job that wrote the review shown, when this page saw it end: the last run to succeed since the page was opened.
   * A run that was stopped or failed wrote nothing, and a review from before the page was opened has no job known.
   */
  writtenBy: string | null;
  /** The sentence for a review that stopped while this page was open. A run the writer stopped says nothing. */
  failure: string | null;
  /** The server's reason for not starting, in its own words, or the sentence for a request that did not get through. */
  problem: string | null;
  /** When reviewing was asked to slow down until, in milliseconds since the epoch. */
  waitUntil: number | null;
  /**
   * Starts a review with this line for the editor; an empty one clears the kept line, and `null` uses the one that is kept.
   * With `fresh` the editor is not told of the earlier rounds. Whether it started.
   */
  start: (brief: string | null, fresh: boolean) => Promise<boolean>;
  stop: () => Promise<void>;
  /** Reads where the review stands again. */
  refresh: () => Promise<void>;
  /** Forgets the sentence for a request that was refused, as a form that is closed has said it. */
  clearProblem: () => void;
}

interface Inputs {
  article: ArticleRef;
  saving: DocumentSaving;
  /** The server says there is no model connection. */
  onNoConnection: () => void;
}

export function useReviewRun({ article, saving, onNoConnection }: Inputs): ReviewRun {
  const { list: state, refresh, refreshSoon } = useRefreshedList(useCallback(() => getReview(article), [article]));
  const [failure, setFailure] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [waitUntil, setWaitUntil] = useState<number | null>(null);
  const [stopping, setStopping] = useState(false);
  const [writtenBy, setWrittenBy] = useState<string | null>(null);
  const followedJob = useRef<string | null>(null);
  const starting = useRef(false);
  const followed = useRef(new Set<string>());

  const job = useFollowedJob({
    // The sentence the server keeps for a run that failed is made fit to show.
    onEnd: ({ status, message }) => {
      setStopping(false);
      if (status === 'failed') setFailure(message ?? 'The review stopped. Try again.');
      if (status === 'succeeded') setWrittenBy(followedJob.current);
      void refresh();
    },
  });
  const { follow, running } = job;
  useEffect(() => {
    followedJob.current = job.jobId;
  });

  // A review started elsewhere, or before this page was opened, is followed to its end like one started here.
  const runningJobId = state?.running?.job_id ?? null;
  useEffect(() => {
    if (runningJobId === null || followed.current.has(runningJobId)) return;
    followed.current.add(runningJobId);
    follow(runningJobId);
  }, [runningJobId, follow]);

  // The article saved is the one that is reviewed, so the review is read again to say whether it has changed since.
  const previousStatus = useRef(saving.status);
  const hasReview = (state?.review ?? null) !== null;
  useEffect(() => {
    if (hasReview && saving.status === 'saved' && previousStatus.current !== 'saved') refreshSoon();
    previousStatus.current = saving.status;
  }, [hasReview, saving.status, refreshSoon]);

  const start = useCallback(
    async (brief: string | null, fresh: boolean) => {
      if (starting.current || running) return false;
      starting.current = true;
      setProblem(null);
      setWaitUntil(null);
      try {
        // The review reads the saved article, so what was typed a moment ago is sent first.
        await saving.saveBeforeLeaving();
        const outcome = await startReview(article, brief === null ? null : brief.trim(), fresh);
        if (outcome.status === 'started') {
          setFailure(null);
          followed.current.add(outcome.jobId);
          follow(outcome.jobId);
          return true;
        }
        if (outcome.status === 'no_connection') onNoConnection();
        else if (outcome.status === 'wait') setWaitUntil(Date.now() + outcome.retryAfter * 1000);
        else setProblem(outcome.detail);
        // A review that is under way already is found in the state, and followed from there.
        if (outcome.status === 'busy') void refresh();
        return false;
      } catch (error) {
        setProblem(error instanceof ApiError ? error.detail : 'The review could not be started.');
        return false;
      } finally {
        starting.current = false;
      }
    },
    [article, saving, running, follow, onNoConnection, refresh],
  );

  const stop = useCallback(async () => {
    setStopping(true);
    try {
      await stopReview(article);
    } catch (error) {
      setStopping(false);
      setProblem(error instanceof ApiError ? error.detail : 'The review could not be stopped. Try again.');
    }
  }, [article]);

  const clearProblem = useCallback(() => {
    setProblem(null);
    setWaitUntil(null);
  }, []);

  return {
    running,
    jobId: job.jobId,
    stopping,
    brief: state?.brief ?? '',
    review: state?.review ?? null,
    writtenBy,
    failure,
    problem,
    waitUntil,
    start,
    stop,
    refresh,
    clearProblem,
  };
}
