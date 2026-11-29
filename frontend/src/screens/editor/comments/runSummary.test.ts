import { describe, expect, it } from 'vitest';

import { lastRun } from '@/test/comments';

import { summaryOf } from './runSummary';

const run = (counts: { proposed?: number; stale?: number; failed?: number; skipped?: number }, status: 'succeeded' | 'failed' | 'cancelled' = 'succeeded') =>
  lastRun({ proposed: 0, stale: 0, failed: 0, skipped: 0, status, ...counts });

describe('how a run went', () => {
  it('counts the edits that were proposed', () => {
    expect(summaryOf(run({ proposed: 1 }))).toBe('1 edit was proposed.');
    expect(summaryOf(run({ proposed: 3 }))).toBe('3 edits were proposed.');
  });

  it('says that nothing was proposed only when nothing at all came of the run', () => {
    expect(summaryOf(run({}))).toBe('No edits were proposed.');
    expect(summaryOf(run({ failed: 1 }))).toBe('1 comment could not be answered. Each card says why.');
  });

  it('gives each count its own sentence, and leaves out the ones that are zero', () => {
    expect(summaryOf(run({ proposed: 2, stale: 1, failed: 2, skipped: 1 }))).toBe(
      '2 edits were proposed. 1 comment changed while the edit was being written, so it needs to be fixed again. 2 comments could not be answered. Each card says why. 1 comment was left out because it was reworded, answered or removed while the edits were being written.',
    );
  });

  it('does not lose a run whose edits all went stale', () => {
    expect(summaryOf(run({ stale: 2 }))).toBe('2 comments changed while the edit was being written, so they need to be fixed again.');
  });

  it('says that a run was stopped', () => {
    expect(summaryOf(run({ proposed: 1 }, 'cancelled'))).toBe('Stopped. 1 edit was proposed.');
  });
});
