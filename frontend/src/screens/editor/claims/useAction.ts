import { useState } from 'react';

import { ApiError } from '@/api/client';

export interface Actions {
  /** The name of the action whose request is out, or `null`. */
  busy: string | null;
  /** The server's sentence for the last action that failed. */
  error: string | null;
  run: (name: string, action: () => Promise<void>) => Promise<void>;
}

/** Runs the panel's actions one at a time, each marking itself busy and saying how it failed. */
export function useAction(): Actions {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (name: string, action: () => Promise<void>) => {
    if (busy !== null) return;
    setBusy(name);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.detail : 'That did not work. Try again.');
    } finally {
      setBusy(null);
    }
  };

  return { busy, error, run };
}
