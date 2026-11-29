/** Following one draft job on its stream: the text as it arrives, and how the job ended. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { useFollowedJob, type JobEnd } from '../useFollowedJob';

/** The longest the preview waits to show text that has arrived; a draft sends a piece per word or so. */
export const PREVIEW_REFRESH_MS = 150;

/** What `draft.done` says: the final text, which the deltas only previewed. */
export interface DraftResult {
  markdown: string;
  words: number;
  sourcesUsed: number;
  sourcesCut: boolean;
}

export type DraftEnd =
  | { kind: 'succeeded'; jobId: string; result: DraftResult | null }
  | { kind: 'failed'; jobId: string; message: string }
  | { kind: 'cancelled'; jobId: string };

interface DraftStream {
  running: boolean;
  /** Everything that has arrived, with its line breaks. */
  text: string;
  words: number;
  /** Follows a job to its end. A job already being followed is let go. */
  follow: (jobId: string) => void;
  /** Lets the job go, and forgets its text. The job itself is not touched. */
  release: () => void;
}

export const countWords = (text: string): number => text.split(/\s+/).filter(Boolean).length;

const textOf = (value: unknown): string => (typeof value === 'string' ? value : '');
const numberOf = (value: unknown): number => (typeof value === 'number' ? value : 0);

function resultOf(payload: Record<string, unknown>): DraftResult | null {
  if (typeof payload.markdown !== 'string') return null;
  return {
    markdown: payload.markdown,
    words: numberOf(payload.words),
    sourcesUsed: numberOf(payload.sources_used),
    sourcesCut: payload.sources_cut === true,
  };
}

function endOf(jobId: string, { status, message }: JobEnd, result: DraftResult | null): DraftEnd {
  if (status === 'succeeded') return { kind: 'succeeded', jobId, result };
  if (status === 'failed') return { kind: 'failed', jobId, message: message ?? 'The draft stopped.' };
  return { kind: 'cancelled', jobId };
}

/** A draft job, followed on its stream. `onEnd` is told once, when the job is over. */
export function useDraftStream(onEnd: (end: DraftEnd) => void): DraftStream {
  const [text, setText] = useState('');
  const followed = useRef('');
  const result = useRef<DraftResult | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const arrived = useRef('');
  const latestOnEnd = useRef(onEnd);
  useEffect(() => {
    latestOnEnd.current = onEnd;
  });

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const showArrived = useCallback(() => {
    clearTimer();
    setText(arrived.current);
  }, [clearTimer]);

  const forgetText = useCallback(() => {
    clearTimer();
    arrived.current = '';
    setText('');
  }, [clearTimer]);

  const job = useFollowedJob({
    onFrame: ({ event, payload }) => {
      if (event === 'draft.delta') {
        arrived.current += textOf(payload.text);
        timer.current ??= setTimeout(showArrived, PREVIEW_REFRESH_MS);
      } else if (event === 'draft.done') {
        result.current = resultOf(payload);
      }
    },
    onEnd: (end) => {
      forgetText();
      latestOnEnd.current(endOf(followed.current, end, result.current));
    },
  });
  const { follow: followJob, release: releaseJob } = job;

  const release = useCallback(() => {
    releaseJob();
    forgetText();
  }, [releaseJob, forgetText]);

  const follow = useCallback(
    (jobId: string) => {
      forgetText();
      followed.current = jobId;
      result.current = null;
      followJob(jobId);
    },
    [followJob, forgetText],
  );

  // The preview's timer must not fire after the screen is gone.
  useEffect(() => clearTimer, [clearTimer]);

  const words = useMemo(() => countWords(text), [text]);
  return { running: job.running, text, words, follow, release };
}
