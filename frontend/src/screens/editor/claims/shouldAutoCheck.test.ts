import { describe, expect, it } from 'vitest';

import {
  AUTO_CHECK_INTERVAL_MS,
  AUTO_CHECK_QUIET_MS,
  autoCheckDelay,
  shouldAutoCheck,
  type AutoCheckInputs,
} from './shouldAutoCheck';

const NOW = Date.parse('2026-03-01T12:00:00Z');
const EARLIER = '2026-03-01T10:00:00Z';
const LATER = '2026-03-01T11:00:00Z';
const MUCH_LATER = '2026-03-01T11:30:00Z';
const DURING_CHECK = '2026-03-01T10:50:00Z';

const claim = (state: AutoCheckInputs['claims'][number]['state'], updated_at: string, checked_at: string | null = null) => ({ state, updated_at, checked_at });

/** Every condition holds; each case below breaks one. */
const READY: AutoCheckInputs = {
  now: NOW,
  savedSince: NOW - AUTO_CHECK_QUIET_MS,
  lastAutoAt: null,
  visible: true,
  checkRunning: false,
  hasReadySource: true,
  connection: 'present',
  stopped: false,
  claims: [claim('unchecked', LATER)],
  lastCheckFinishedAt: EARLIER,
  lastCheckDiscarded: 0,
  followedCheck: null,
};

describe('whether a check starts by itself', () => {
  it('does when the text has been saved for twenty seconds and a claim wants a check', () => {
    expect(shouldAutoCheck(READY)).toBe(true);
  });

  it.each<[string, Partial<AutoCheckInputs>]>([
    ['the text is not saved', { savedSince: null }],
    ['the text was saved less than twenty seconds ago', { savedSince: NOW - AUTO_CHECK_QUIET_MS + 1 }],
    ['the last automatic check was less than two minutes ago', { lastAutoAt: NOW - AUTO_CHECK_INTERVAL_MS + 1 }],
    ['the page is hidden', { visible: false }],
    ['a check is running', { checkRunning: true }],
    ['no source has been read', { hasReadySource: false }],
    ['there is no model connection', { connection: 'none' }],
    ['it is not known whether there is a model connection', { connection: 'unknown' }],
    ['an automatic check failed and no manual one has worked since', { stopped: true }],
    ['there are no claims', { claims: [] }],
    ['every claim is evidence-linked, contradicted or resolved', { claims: [claim('evidence_linked', LATER), claim('contradicted', LATER), claim('resolved', LATER)] }],
    ['no claim changed since the last check ended', { claims: [claim('unchecked', EARLIER)] }],
  ])('does not when %s', (_, change) => {
    expect(shouldAutoCheck({ ...READY, ...change })).toBe(false);
  });

  it.each(['unchecked', 'needs_rechecking', 'unsupported'] as const)('does for a %s claim', (state) => {
    expect(shouldAutoCheck({ ...READY, claims: [claim(state, LATER)] })).toBe(true);
  });

  it('does when no check has run yet, whenever the claim changed', () => {
    expect(shouldAutoCheck({ ...READY, lastCheckFinishedAt: null, claims: [claim('unchecked', EARLIER)] })).toBe(true);
  });

  it('does once two minutes have passed since the last automatic check', () => {
    expect(shouldAutoCheck({ ...READY, lastAutoAt: NOW - AUTO_CHECK_INTERVAL_MS })).toBe(true);
  });
});

describe('a claim that changed while a check was running', () => {
  /** The check ended at LATER; the claim was last judged before the edit, which came before the end. */
  const EDITED_DURING = { lastCheckFinishedAt: LATER, claims: [claim('needs_rechecking', DURING_CHECK, EARLIER)] };

  it('is checked again, because it is compared with its own last judgement and not with the end of the check', () => {
    expect(shouldAutoCheck({ ...READY, ...EDITED_DURING })).toBe(true);
  });

  it('is not checked again once a judgement is newer than its last change', () => {
    expect(shouldAutoCheck({ ...READY, lastCheckFinishedAt: LATER, claims: [claim('unsupported', EARLIER, LATER)] })).toBe(false);
  });

  it('is not checked again when the judgement and the change are the same moment', () => {
    expect(shouldAutoCheck({ ...READY, claims: [claim('unsupported', LATER, LATER)] })).toBe(false);
  });

  it('is judged against the end of the check while it has never been judged', () => {
    expect(shouldAutoCheck({ ...READY, lastCheckFinishedAt: LATER, claims: [claim('unchecked', EARLIER)] })).toBe(false);
  });
});

describe('a claim a finished check left in a state that wants a check', () => {
  /** The check read the article at EARLIER and ended at LATER; the claim was last changed before it read. */
  const CHECKED = { lastCheckFinishedAt: LATER, claims: [claim('unsupported', EARLIER, EARLIER)] };

  it.each(['unchecked', 'unsupported'] as const)('is not checked again when it is %s and nothing changed since the check', (state) => {
    expect(shouldAutoCheck({ ...READY, lastCheckFinishedAt: LATER, claims: [claim(state, EARLIER, EARLIER)] })).toBe(false);
  });

  it('stays quiet however long the page stays open, so that a check never starts the next one', () => {
    expect(shouldAutoCheck({ ...READY, ...CHECKED, lastAutoAt: NOW - 10 * AUTO_CHECK_INTERVAL_MS })).toBe(false);
  });

  it('is checked again once the writer changes it after the check', () => {
    expect(shouldAutoCheck({ ...READY, lastCheckFinishedAt: LATER, claims: [claim('unsupported', MUCH_LATER, EARLIER)] })).toBe(true);
  });
});

describe('a check that left results out', () => {
  /** The claim was created while the check ran, so the end of that check is later than its last change. */
  const NEWLY_MARKED = [claim('unchecked', LATER)];
  const LEFT_OUT: Partial<AutoCheckInputs> = { lastCheckFinishedAt: MUCH_LATER, lastCheckDiscarded: 2, claims: NEWLY_MARKED };

  it('is followed by one more check, which a check that left nothing out is not', () => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, lastCheckDiscarded: 0 })).toBe(false);
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT })).toBe(true);
  });

  it('is not followed by a second one for the same check', () => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, followedCheck: MUCH_LATER })).toBe(false);
  });

  it('is followed again after a later check that also left results out', () => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, followedCheck: LATER })).toBe(true);
  });

  it('is not followed when no claim wants a check', () => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, claims: [claim('evidence_linked', LATER), claim('resolved', LATER)] })).toBe(false);
  });

  it('is not followed when the only claims left in a state that wants a check were read by that check and not changed since', () => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, claims: [claim('unchecked', EARLIER, EARLIER), claim('unsupported', EARLIER, EARLIER)] })).toBe(false);
  });

  it('is followed when a claim changed after its check, even beside one read and left alone', () => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, claims: [claim('unchecked', EARLIER, EARLIER), claim('unsupported', MUCH_LATER, EARLIER)] })).toBe(true);
  });

  it.each<[string, Partial<AutoCheckInputs>]>([
    ['the text was saved less than twenty seconds ago', { savedSince: NOW - AUTO_CHECK_QUIET_MS + 1 }],
    ['the last automatic check was less than two minutes ago', { lastAutoAt: NOW - AUTO_CHECK_INTERVAL_MS + 1 }],
    ['the page is hidden', { visible: false }],
    ['a check is running', { checkRunning: true }],
    ['no source has been read', { hasReadySource: false }],
    ['there is no model connection', { connection: 'none' }],
    ['an automatic check failed', { stopped: true }],
  ])('keeps the limits: not followed when %s', (_, change) => {
    expect(shouldAutoCheck({ ...READY, ...LEFT_OUT, ...change })).toBe(false);
  });
});

describe('how long until the time conditions can hold', () => {
  it('is nothing to wait for while text is unsaved', () => {
    expect(autoCheckDelay({ now: NOW, savedSince: null, lastAutoAt: null })).toBeNull();
  });

  it('is what is left of the twenty quiet seconds', () => {
    expect(autoCheckDelay({ now: NOW, savedSince: NOW - 5000, lastAutoAt: null })).toBe(AUTO_CHECK_QUIET_MS - 5000);
  });

  it('is what is left of the two minutes when that is longer', () => {
    expect(autoCheckDelay({ now: NOW, savedSince: NOW - 60_000, lastAutoAt: NOW - 30_000 })).toBe(AUTO_CHECK_INTERVAL_MS - 30_000);
  });

  it('is nothing when both have passed', () => {
    expect(autoCheckDelay({ now: NOW, savedSince: NOW - 60_000, lastAutoAt: NOW - 200_000 })).toBe(0);
  });
});
