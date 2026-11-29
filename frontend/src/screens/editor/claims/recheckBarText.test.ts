import { describe, expect, it } from 'vitest';

import { outcomeMessage, waitingMessage } from './recheckBarText';

const waiting = (recheck: number, edited: number, unchecked: number) => ({
  ids: Array.from({ length: recheck + edited + unchecked }, (_, at) => `c-${at}`),
  recheck,
  edited,
  unchecked,
});

describe('what the recheck bar says is waiting', () => {
  it.each([
    [waiting(3, 0, 0), '3 claims need rechecking.'],
    [waiting(1, 0, 0), '1 claim needs rechecking.'],
    [waiting(0, 0, 2), '2 claims have not been checked yet.'],
    [waiting(0, 0, 1), '1 claim has not been checked yet.'],
    [waiting(1, 0, 2), '3 claims need checking.'],
    [waiting(0, 2, 0), 'The article changed since the last check.'],
  ])('%j: %s', (due, sentence) => {
    expect(waitingMessage(due, null)).toBe(sentence);
  });

  it('adds that results of the last check were left out, which is what the banner used to say', () => {
    expect(waitingMessage(waiting(1, 0, 0), { discarded: 2 })).toBe(
      '1 claim needs rechecking. Some results of the last check were not used because the article or its sources changed while it ran.',
    );
  });
});

describe('what the bar says when a check has ended', () => {
  const counts = { unchecked: 0, evidence_linked: 0, needs_rechecking: 0, unsupported: 0, contradicted: 0, resolved: 0 };

  it('lists what was found, findings first', () => {
    expect(outcomeMessage({ ...counts, evidence_linked: 2, contradicted: 1, unsupported: 3 })).toBe('Checked. 1 contradicted, 3 potentially unsupported, 2 linked.');
  });

  it('is only "Checked." when there is nothing to list', () => {
    expect(outcomeMessage(counts)).toBe('Checked.');
  });
});
