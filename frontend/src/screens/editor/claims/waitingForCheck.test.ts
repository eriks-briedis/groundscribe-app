import { describe, expect, it } from 'vitest';

import { claim } from '@/test/claims';

import { waitingForCheck } from './waitingForCheck';

const FINISHED = '2026-03-01T10:00:00Z';
const BEFORE = '2026-03-01T09:00:00Z';
const AFTER = '2026-03-01T11:00:00Z';

describe('the claims a check is due for', () => {
  it('counts claims the server marked as needing another check, and claims never checked', () => {
    const due = waitingForCheck(
      [claim({ id: 'c-2', state: 'needs_rechecking' }), claim({ id: 'c-1', state: 'unchecked' }), claim({ id: 'c-3', state: 'evidence_linked' })],
      true,
      FINISHED,
    );

    expect(due).toEqual({ ids: ['c-1', 'c-2'], recheck: 1, edited: 0, unchecked: 1 });
  });

  it('counts a verdict the writer edited since it was given, as the automatic check does', () => {
    const due = waitingForCheck(
      [
        claim({ id: 'c-1', state: 'unsupported', checked_at: BEFORE, updated_at: AFTER }),
        claim({ id: 'c-2', state: 'unsupported', checked_at: AFTER, updated_at: BEFORE }),
      ],
      true,
      FINISHED,
    );

    expect(due).toEqual({ ids: ['c-1'], recheck: 0, edited: 1, unchecked: 0 });
  });

  it('leaves a claim a finished check judged unsupported alone, and takes it again when the writer changed it after', () => {
    const judged = claim({ id: 'c-1', state: 'unsupported', checked_at: BEFORE, updated_at: BEFORE });

    expect(waitingForCheck([judged], true, FINISHED).ids).toEqual([]);
    expect(waitingForCheck([{ ...judged, updated_at: AFTER }], true, FINISHED).ids).toEqual(['c-1']);
  });

  it('leaves a claim a finished check read as not factual alone, and takes it again when the writer changed it after', () => {
    const read = claim({ id: 'c-1', state: 'unchecked', kind: 'opinion', checked_at: BEFORE, updated_at: BEFORE });

    expect(waitingForCheck([read], true, FINISHED).ids).toEqual([]);
    expect(waitingForCheck([{ ...read, updated_at: AFTER }], true, FINISHED)).toEqual({ ids: ['c-1'], recheck: 0, edited: 0, unchecked: 1 });
  });

  it('counts a claim never checked even when the last check ended after it was made', () => {
    expect(waitingForCheck([claim({ state: 'unchecked', checked_at: null, updated_at: BEFORE })], true, FINISHED).ids).toEqual(['c-1']);
  });

  it('leaves evidence-linked, contradicted and resolved claims alone', () => {
    const due = waitingForCheck(
      [claim({ state: 'evidence_linked' }), claim({ id: 'c-2', state: 'contradicted' }), claim({ id: 'c-3', state: 'resolved' })],
      true,
      FINISHED,
    );

    expect(due.ids).toEqual([]);
  });

  it('is empty with no source to compare with', () => {
    expect(waitingForCheck([claim({ state: 'needs_rechecking' })], false, null).ids).toEqual([]);
  });
});
