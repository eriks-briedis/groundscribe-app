/** Following one draft job on its stream: the text as it arrives, and how the job ended. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { subscribeToJob, type JobEvent } from '@/api/jobs';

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

/** A frame from a job's stored events carries its fields under `payload`. */
function payloadOf(data: Record<string, unknown>): Record<string, unknown> {
  const payload = data.payload;
  return typeof payload === 'object' && payload !== null ? (payload as Record<string, unknown>) : {};
}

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

function endOf(jobId: string, data: Record<string, unknown>, result: DraftResult | null): DraftEnd {
  if (data.status === 'succeeded') return { kind: 'succeeded', jobId, result };
  if (data.status === 'failed') {
    return { kind: 'failed', jobId, message: typeof data.error_message === 'string' ? data.error_message : 'The draft stopped.' };
  }
  return { kind: 'cancelled', jobId };
}

/** A draft job, followed on its stream. `onEnd` is told once, when the job is over. */
export function useDraftStream(onEnd: (end: DraftEnd) => void): DraftStream {
  const [running, setRunning] = useState(false);
  const [text, setText] = useState('');
  const stream = useRef<(() => void) | null>(null);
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

  const release = useCallback(() => {
    stream.current?.();
    stream.current = null;
    clearTimer();
    arrived.current = '';
    setText('');
    setRunning(false);
  }, [clearTimer]);

  const follow = useCallback(
    (jobId: string) => {
      release();
      setRunning(true);
      let result: DraftResult | null = null;
      let open = true;
      const unsubscribe = subscribeToJob(jobId, (event: JobEvent) => {
        // Frames that were already on their way when the job was let go are not for anyone.
        if (!open) return;
        const { data } = event;
        if (event.event === 'draft.delta') {
          arrived.current += textOf(payloadOf(data).text);
          timer.current ??= setTimeout(showArrived, PREVIEW_REFRESH_MS);
        } else if (event.event === 'draft.done') {
          result = resultOf(payloadOf(data));
        } else if (event.event === 'job.status' && data.terminal === true) {
          release();
          latestOnEnd.current(endOf(jobId, data, result));
        }
      });
      stream.current = () => {
        open = false;
        unsubscribe();
      };
    },
    [release, showArrived],
  );

  useEffect(() => release, [release]);

  const words = useMemo(() => countWords(text), [text]);
  return { running, text, words, follow, release };
}
