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
  claims: [{ state: 'unchecked', updated_at: LATER }],
  lastCheckFinishedAt: EARLIER,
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
    ['every claim is evidence-linked, contradicted or resolved', { claims: [{ state: 'evidence_linked', updated_at: LATER }, { state: 'contradicted', updated_at: LATER }, { state: 'resolved', updated_at: LATER }] }],
    ['no claim changed since the last check ended', { claims: [{ state: 'unchecked', updated_at: EARLIER }] }],
  ])('does not when %s', (_, change) => {
    expect(shouldAutoCheck({ ...READY, ...change })).toBe(false);
  });

  it.each(['unchecked', 'needs_rechecking', 'unsupported'] as const)('does for a %s claim', (state) => {
    expect(shouldAutoCheck({ ...READY, claims: [{ state, updated_at: LATER }] })).toBe(true);
  });

  it('does when no check has run yet, whenever the claim changed', () => {
    expect(shouldAutoCheck({ ...READY, lastCheckFinishedAt: null, claims: [{ state: 'unchecked', updated_at: EARLIER }] })).toBe(true);
  });

  it('does once two minutes have passed since the last automatic check', () => {
    expect(shouldAutoCheck({ ...READY, lastAutoAt: NOW - AUTO_CHECK_INTERVAL_MS })).toBe(true);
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
