import { useCallback, useEffect, useRef, useState } from 'react';

import type { ProjectClaimsState } from '../claims/useProjectClaims';

/** How long after the last accepted edit the claims are checked, when edits are still waiting for a decision. */
export const CHECK_DELAY_MS = 20_000;

/**
 * The claims check that follows accepted edits, made once for a batch.
 *
 * An accepted edit makes its claims worth looking at again, but a check of the whole article after each
 * one would spend the writer's model on a sentence at a time. The check starts when no edit is waiting any
 * more, or `CHECK_DELAY_MS` after the last accepted one, whichever comes first. One that is asked for
 * while a check is running waits for it to end, and is then made, so no edit goes unlooked at.
 *
 * Returns what to call after an edit was accepted.
 */
export function useCheckAfterReview(claims: ProjectClaimsState, nothingWaiting: boolean): () => void {
  const [state, setState] = useState<'idle' | 'wanted' | 'due'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef(claims);
  useEffect(() => {
    latest.current = claims;
  });

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const accepted = useCallback(() => {
    clearTimer();
    setState('wanted');
    timer.current = setTimeout(() => setState('due'), CHECK_DELAY_MS);
  }, [clearTimer]);

  const checking = claims.check.running;
  useEffect(() => {
    if (state === 'idle' || (state === 'wanted' && !nothingWaiting) || checking) return;
    clearTimer();
    setState('idle');
    if (latest.current.canCheck) void latest.current.checkNow();
  }, [state, nothingWaiting, checking, clearTimer]);

  useEffect(() => clearTimer, [clearTimer]);

  return accepted;
}
