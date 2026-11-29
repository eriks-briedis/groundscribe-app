import { describe, expect, it } from 'vitest';

import { excerpt } from './excerpt';

describe('excerpt', () => {
  it('leaves a short text as it is, on one line', () => {
    expect(excerpt('The old index\npassed.')).toBe('The old index passed.');
  });

  it('cuts a long text between words and says it goes on', () => {
    expect(excerpt('We moved the retrieval suite to the new index last week and read it as a decent first result.')).toBe(
      'We moved the retrieval suite to the new index…',
    );
  });

  it('cuts a long word where it must, without a dangling comma', () => {
    expect(excerpt(`${'x'.repeat(60)}`)).toBe(`${'x'.repeat(48)}…`);
    expect(excerpt('Alpha beta gamma delta epsilon zeta eta theta iota, kappa lambda')).toBe('Alpha beta gamma delta epsilon zeta eta theta…');
  });
});
