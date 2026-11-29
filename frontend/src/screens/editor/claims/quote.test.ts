import { describe, expect, it } from 'vitest';

import { splitAtQuote } from './quote';

describe('cutting a passage around its quote', () => {
  it('cuts the text before, at and after the quote', () => {
    expect(splitAtQuote('Suite: retrieval-v2. 6 of 10 tests passed.', '6 of 10 tests passed')).toEqual({
      before: 'Suite: retrieval-v2. ',
      quote: '6 of 10 tests passed',
      after: '.',
    });
  });

  it('finds a quote whose whitespace differs from the text\'s', () => {
    expect(splitAtQuote('Suite:  6 of\n10   tests passed.', '6 of 10 tests passed')).toEqual({
      before: 'Suite:  ',
      quote: '6 of\n10   tests passed',
      after: '.',
    });
  });

  it('finds a quote with spaces at its ends', () => {
    expect(splitAtQuote('one two three', ' two ')?.quote).toBe('two');
  });

  it('gives nothing when the quote is not in the text, or is empty', () => {
    expect(splitAtQuote('Reranker was on for this run.', '6 of 10')).toBeNull();
    expect(splitAtQuote('Reranker was on for this run.', '  ')).toBeNull();
  });
});
