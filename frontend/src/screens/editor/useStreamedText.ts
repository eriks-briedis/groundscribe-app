/** Text that arrives in pieces, shown to the writer as it does: a draft, or a revision of the article. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

/** The longest the preview waits to show text that has arrived; a model sends a piece per word or so. */
export const PREVIEW_REFRESH_MS = 150;

export const countWords = (text: string): number => text.split(/\s+/).filter(Boolean).length;

export interface StreamedText {
  /** Everything that has arrived and been shown, with its line breaks. */
  text: string;
  words: number;
  /** Takes a piece in. It is shown within `PREVIEW_REFRESH_MS`, with whatever arrives meanwhile. */
  add: (piece: string) => void;
  /** Forgets everything. */
  reset: () => void;
}

export function useStreamedText(): StreamedText {
  const [text, setText] = useState('');
  const arrived = useRef('');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const show = useCallback(() => {
    clearTimer();
    setText(arrived.current);
  }, [clearTimer]);

  const add = useCallback(
    (piece: string) => {
      arrived.current += piece;
      timer.current ??= setTimeout(show, PREVIEW_REFRESH_MS);
    },
    [show],
  );

  const reset = useCallback(() => {
    clearTimer();
    arrived.current = '';
    setText('');
  }, [clearTimer]);

  // The timer must not fire after the screen is gone.
  useEffect(() => clearTimer, [clearTimer]);

  const words = useMemo(() => countWords(text), [text]);
  return { text, words, add, reset };
}
