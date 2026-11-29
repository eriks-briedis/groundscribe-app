import { describe, expect, it } from 'vitest';

import { countsSentence, figuresSentence, removedCommentsSentence, withCodeSpans } from './reviewText';

const counts = (change: Partial<Parameters<typeof countsSentence>[0]>) => ({ unchanged: 0, moved: 0, rewritten: 0, added: 0, removed: 0, ...change });

describe('countsSentence', () => {
  it('says how many paragraphs change and how many stay', () => {
    expect(countsSentence(counts({ rewritten: 2, added: 1, moved: 3, unchanged: 4 }))).toBe('2 paragraphs rewritten, 1 added, 3 moved, 4 unchanged.');
  });

  it('names the paragraphs once, at the first count that is not zero', () => {
    expect(countsSentence(counts({ rewritten: 1, unchanged: 5 }))).toBe('1 paragraph rewritten, 5 unchanged.');
    expect(countsSentence(counts({ removed: 2, unchanged: 1 }))).toBe('2 paragraphs removed, 1 unchanged.');
  });

  it('says when nothing differs', () => {
    expect(countsSentence(counts({}))).toBe('The revision reads the same as your article.');
  });
});

describe('removedCommentsSentence', () => {
  it('says how many comments go with the paragraphs that are rewritten', () => {
    expect(removedCommentsSentence(3)).toBe('3 comments are on paragraphs this revision rewrites and will be removed.');
    expect(removedCommentsSentence(1)).toBe('1 comment is on a paragraph this revision rewrites and will be removed.');
  });

  it('says nothing when there are none', () => {
    expect(removedCommentsSentence(0)).toBeNull();
  });
});

describe('figuresSentence', () => {
  it('lists the figures that nothing states', () => {
    expect(figuresSentence(['4', '12%'])).toBe('Contains figures that are in neither your article, your notes nor your sources: 4, 12%.');
  });
});

describe('withCodeSpans', () => {
  it('marks what is between backticks as code and leaves the backticks out', () => {
    expect(withCodeSpans('I left a `[TODO: the date]` marker.')).toEqual([
      { code: false, text: 'I left a ' },
      { code: true, text: '[TODO: the date]' },
      { code: false, text: ' marker.' },
    ]);
  });

  it('keeps a backtick that has no partner', () => {
    expect(withCodeSpans('one ` alone')).toEqual([{ code: false, text: 'one ` alone' }]);
  });

  it('is empty for no text', () => {
    expect(withCodeSpans('')).toEqual([]);
  });
});
