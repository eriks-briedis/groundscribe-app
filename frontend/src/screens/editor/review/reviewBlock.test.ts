import { describe, expect, it } from 'vitest';

import { reviewBlock, reviewBlockTitle } from './reviewBlock';

const none = { running: false, drafting: false, revising: false, fixing: false, connectionMissing: false, empty: false };

describe('what stops a review', () => {
  it('is nothing when nothing is under way, there is a connection and the article has text', () => {
    expect(reviewBlock(none)).toBeNull();
  });

  it.each([
    [{ running: true }, 'running'],
    [{ drafting: true }, 'draft'],
    [{ revising: true }, 'revising'],
    [{ fixing: true }, 'edits'],
    [{ connectionMissing: true }, 'connection'],
    [{ empty: true }, 'empty'],
  ] as const)('is %j: %s', (reason, block) => {
    expect(reviewBlock({ ...none, ...reason })).toBe(block);
  });

  it('names the work that is under way before the connection and the empty article', () => {
    expect(reviewBlock({ ...none, drafting: true, connectionMissing: true, empty: true })).toBe('draft');
  });

  it('has a sentence for each, and none for nothing', () => {
    expect(reviewBlockTitle(null)).toBeUndefined();
    expect(reviewBlockTitle('connection')).toBe('Reviewing needs a model connection. Add one in Settings.');
    expect(reviewBlockTitle('empty')).toBe('There is nothing to review yet. Write or draft the article first.');
  });
});
