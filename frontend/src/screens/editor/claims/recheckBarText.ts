import type { ClaimCounts } from '@/api/claims';

import type { DiscardNotice } from './useCheckJob';
import type { WaitingClaims } from './waitingForCheck';

const claimsOf = (count: number) => (count === 1 ? '1 claim' : `${count} claims`);

/** What is due, in a sentence that says why. */
export function waitingMessage(waiting: WaitingClaims, notice: DiscardNotice | null): string {
  const count = waiting.ids.length;
  let sentence: string;
  if (waiting.unchecked === count) sentence = `${claimsOf(count)} ${count === 1 ? 'has' : 'have'} not been checked yet.`;
  else if (waiting.recheck === 0) sentence = 'The article changed since the last check.';
  else if (waiting.unchecked === 0) sentence = `${claimsOf(count)} ${count === 1 ? 'needs' : 'need'} rechecking.`;
  else sentence = `${claimsOf(count)} ${count === 1 ? 'needs' : 'need'} checking.`;
  return notice === null ? sentence : `${sentence} Some results of the last check were not used because the article or its sources changed while it ran.`;
}

/** How a check ended, in the words of the rail: "Checked. 1 contradicted, 2 linked." */
export function outcomeMessage(counts: ClaimCounts): string {
  const found = [
    [counts.contradicted, 'contradicted'],
    [counts.unsupported, 'potentially unsupported'],
    [counts.evidence_linked, 'linked'],
  ] as const;
  const parts = found.filter(([count]) => count > 0).map(([count, word]) => `${count} ${word}`);
  return parts.length === 0 ? 'Checked.' : `Checked. ${parts.join(', ')}.`;
}
