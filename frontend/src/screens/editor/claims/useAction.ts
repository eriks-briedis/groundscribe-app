import { useState } from 'react';

import { ApiError } from '@/api/client';

/** A refusal the screen words itself. Its message is shown to the writer as it is. */
export class Refusal extends Error {}

/** The sentence for a failure: the server's own, the screen's own, or a plain one. */
export function failureSentence(failure: unknown): string {
  if (failure instanceof ApiError) return failure.detail;
  return failure instanceof Refusal ? failure.message : 'That did not work. Try again.';
}

export interface Actions {
  /** The name of the action whose request is out, or `null`. */
  busy: string | null;
  /** The server's sentence for the last action that failed. */
  error: string | null;
  /** Whether the action worked. */
  run: (name: string, action: () => Promise<void>) => Promise<boolean>;
}

/** Runs the panel's actions one at a time, each marking itself busy and saying how it failed. */
export function useAction(): Actions {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (name: string, action: () => Promise<void>) => {
    if (busy !== null) return false;
    setBusy(name);
    setError(null);
    try {
      await action();
      return true;
    } catch (failure) {
      setError(failureSentence(failure));
      return false;
    } finally {
      setBusy(null);
    }
  };

  return { busy, error, run };
}
