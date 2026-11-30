import { describe, expect, it } from 'vitest';

import { operation } from '@/test/traces';

import { OUTCOME_NAMES, RETRY_NAMES, STATUS_NAMES, formatCalls, formatDuration, formatTokens, kindName, statusOf, stoppedByTheWriter } from './words';

describe('the name of an operation', () => {
  it.each([
    ['draft_article', 'Draft'],
    ['check_claims', 'Claim check'],
    ['propose_edits', 'Fix comments'],
    ['revise_article', 'Revise article'],
    ['review_article', 'Review'],
    ['test_connection', 'Connection test'],
  ])('says %s as %s', (kind, name) => expect(kindName(kind)).toBe(name));

  it('shows a kind it does not know as it was stored, even one that is a property of every object', () => {
    expect(kindName('summarise_sources')).toBe('summarise_sources');
    expect(kindName('constructor')).toBe('constructor');
  });
});

describe('a run the writer stopped', () => {
  it.each(['Cancelled', 'Cancelled by the writer.'])('is stopped, not failed, when the server records %s as its error', (error) => {
    const stopped = operation({ status: 'failed', error });

    expect(stoppedByTheWriter(stopped)).toBe(true);
    expect(statusOf(stopped)).toBe('cancelled');
    expect(STATUS_NAMES[statusOf(stopped)]).toBe('Stopped');
  });

  it('is still a failure when it failed for any other reason, or has not failed', () => {
    expect(statusOf(operation({ status: 'failed', error: 'The model endpoint did not answer.' }))).toBe('failed');
    expect(statusOf(operation({ status: 'failed', error: null }))).toBe('failed');
    expect(statusOf(operation({ status: 'succeeded', error: 'Cancelled' }))).toBe('succeeded');
    expect(statusOf(operation({ status: 'running' }))).toBe('running');
  });
});

describe('words for how things ended', () => {
  it('has a plain sentence for every status, outcome and reason for a retry the server can name', () => {
    expect(Object.keys(STATUS_NAMES)).toHaveLength(4);
    expect(Object.keys(OUTCOME_NAMES)).toHaveLength(9);
    expect(Object.keys(RETRY_NAMES)).toHaveLength(5);
    for (const sentence of [...Object.values(STATUS_NAMES), ...Object.values(OUTCOME_NAMES), ...Object.values(RETRY_NAMES)]) {
      expect(sentence).not.toMatch(/_/);
    }
  });
});

describe('numbers for reading', () => {
  it('gives a duration the unit a person would use', () => {
    expect(formatDuration(0)).toBe('0 ms');
    expect(formatDuration(420)).toBe('420 ms');
    expect(formatDuration(12_400)).toBe('12.4 s');
    expect(formatDuration(59_940)).toBe('59.9 s');
    expect(formatDuration(59_960)).toBe('1 min 0 s');
    expect(formatDuration(125_000)).toBe('2 min 5 s');
    expect(formatDuration(3_780_000)).toBe('1 h 3 min');
  });

  it('separates thousands in the tokens, in and out', () => {
    expect(formatTokens(18_203, 1_112)).toBe('18,203 in · 1,112 out');
    expect(formatTokens(0, 0)).toBe('0 in · 0 out');
  });

  it('counts calls, and the ones that failed', () => {
    expect(formatCalls(0, 0)).toBe('No calls');
    expect(formatCalls(1, 0)).toBe('1 call');
    expect(formatCalls(3, 0)).toBe('3 calls');
    expect(formatCalls(3, 1)).toBe('3 calls, 1 failed');
  });
});
