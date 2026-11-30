import { useState, type RefObject } from 'react';

import { copyShortcut } from './copyShortcut';
import { selectContents } from './selectContents';

export interface Copying {
  /** What to say, or `null` before anything was copied. */
  message: string | null;
  /** Puts `text` on the clipboard; where the browser will not allow that, selects `shown` so that one keystroke does. */
  copy: (text: string, shown: RefObject<HTMLElement | null>) => Promise<void>;
}

/** Copying text with a sentence about how it went. */
export function useCopy(): Copying {
  const [message, setMessage] = useState<string | null>(null);

  const copy = async (text: string, shown: RefObject<HTMLElement | null>) => {
    try {
      await navigator.clipboard.writeText(text);
      setMessage('Copied.');
    } catch {
      // The clipboard is unavailable over plain HTTP; selecting the text leaves one keystroke.
      selectContents(shown.current);
      setMessage(`Could not copy. The text is selected: press ${copyShortcut()}.`);
    }
  };

  return { message, copy };
}
