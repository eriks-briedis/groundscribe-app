import { describe, expect, it } from 'vitest';

import { articleNote, review, reviewNote } from '@/test/review';

import { acceptedSummary, anchorOf, decidedNotes, decidedSummary, isUnweighed, openNotes, optional, toSettle, withContext } from './notes';

describe('where a note points', () => {
  it('is the block, the range in it and the quote, for a note about a passage', () => {
    expect(anchorOf(reviewNote())).toEqual({ blockId: 'intro', start: 0, end: 19, quote: 'We moved the suite.' });
  });

  it('is nowhere for a note about the whole article', () => {
    expect(anchorOf(articleNote())).toBeNull();
  });

  it('is nowhere for a note about a passage that was not found', () => {
    expect(anchorOf(reviewNote({ target: null }))).toBeNull();
  });
});

describe('telling the notes apart', () => {
  const notes = [reviewNote({ id: 'a' }), reviewNote({ id: 'b', status: 'accepted' }), reviewNote({ id: 'c', status: 'discarded' }), reviewNote({ id: 'd' })];

  it('keeps the open notes in the order the editor gave them', () => {
    expect(openNotes(review({ notes })).map(({ id }) => id)).toEqual(['a', 'd']);
  });

  it('keeps the decided notes in the same order', () => {
    expect(decidedNotes(review({ notes })).map(({ id }) => id)).toEqual(['b', 'c']);
  });
});

describe('the line of what was decided', () => {
  it.each([
    [[{ status: 'accepted' }, { status: 'accepted' }, { status: 'accepted' }, { status: 'discarded' }, { status: 'discarded' }], '3 accepted, 2 discarded'],
    [[{ status: 'accepted' }], '1 accepted'],
    [[{ status: 'discarded' }], '1 discarded'],
  ] as const)('counts %j', (decided, line) => {
    expect(decidedSummary(decided.map((each) => reviewNote(each)))).toBe(line);
  });
});

describe('what accepting all says', () => {
  it.each([
    [3, 0, '3 notes accepted as comments.'],
    [1, 0, '1 note accepted as a comment.'],
    [2, 1, '2 notes accepted as comments. 1 could not be placed: its passage is not in the article any more. Keep it as a note on the whole article, or discard it.'],
    [0, 2, '2 could not be placed: their passages are not in the article any more. Keep them as notes on the whole article, or discard them.'],
  ])('for %i accepted and %i not placed', (accepted, unplaced, sentence) => {
    expect(acceptedSummary(accepted, unplaced)).toBe(sentence);
  });
});

describe('the words of a note kept on the whole article', () => {
  it('begin with the passage on one line, as the server begins them', () => {
    expect(withContext('Gone\n  words.', 'Cut it.')).toBe('About "Gone words.": Cut it.');
  });

  it('cut a long passage at 200 characters', () => {
    const words = withContext('a'.repeat(300), 'Cut it.');
    expect(words).toBe(`About "${'a'.repeat(199)}…": Cut it.`);
  });

  it('are the words alone when the passage would push them over what a comment holds', () => {
    const body = 'x'.repeat(1990);
    expect(withContext('Gone words.', body)).toBe(body);
    expect(Array.from(withContext('a'.repeat(300), 'x'.repeat(1700))).length).toBeLessThanOrEqual(2000);
  });
});

describe('the weight of a note', () => {
  const notes = [reviewNote({ id: 'a', weight: 'must' }), reviewNote({ id: 'b', weight: 'could' }), reviewNote({ id: 'c', weight: 'must' })];

  it('divides the open notes into those to settle and the optional ones, in the order given', () => {
    expect(toSettle(notes).map(({ id }) => id)).toEqual(['a', 'c']);
    expect(optional(notes).map(({ id }) => id)).toEqual(['b']);
  });

  it('is unweighed in a review that asks for something to be settled and has no note that must be', () => {
    const optionalOnly = [reviewNote({ weight: 'could' })];

    expect(isUnweighed(review({ verdict: 'nearly_ready', notes: optionalOnly }))).toBe(true);
    expect(isUnweighed(review({ verdict: 'not_ready', notes: optionalOnly }))).toBe(true);
    expect(isUnweighed(review({ verdict: 'ready', notes: optionalOnly }))).toBe(false);
    expect(isUnweighed(review({ verdict: 'nearly_ready', notes }))).toBe(false);
  });
});
