import type { Claim } from '@/api/claims';

import { readAndUnchanged, wantsCheck } from './shouldAutoCheck';

export interface WaitingClaims {
  /** Sorted, so that the same set always has the same key. */
  ids: readonly string[];
  /** Claims the server marked as needing another check: the sentence or a source changed. */
  recheck: number;
  /** Claims with a verdict that the writer edited since it was given. */
  edited: number;
  /** Claims that were marked and never checked. */
  unchecked: number;
}

const NONE: WaitingClaims = { ids: [], recheck: 0, edited: 0, unchecked: 0 };

/**
 * The claims a check is due for.
 *
 * Those whose verdict is out of date, those never checked, and any the automatic check would
 * pick up because they changed since the last one: that is `wantsCheck`, so that this and the
 * automatic check never disagree about what "out of date" means. A claim a check has read stays
 * `unchecked` when it read it as not factual; it is not due until it changes. With nothing to
 * compare them with, nothing is due.
 */
export function waitingForCheck(claims: readonly Claim[], hasReadySource: boolean, lastCheckFinishedAt: string | null): WaitingClaims {
  if (!hasReadySource) return NONE;
  const due = claims.filter((claim) => claim.state === 'needs_rechecking' || (claim.state === 'unchecked' && !readAndUnchanged(claim)) || wantsCheck(claim, lastCheckFinishedAt));
  if (due.length === 0) return NONE;
  return {
    ids: due.map((claim) => claim.id).sort(),
    recheck: due.filter((claim) => claim.state === 'needs_rechecking').length,
    edited: due.filter((claim) => claim.state !== 'needs_rechecking' && claim.state !== 'unchecked').length,
    unchecked: due.filter((claim) => claim.state === 'unchecked').length,
  };
}
