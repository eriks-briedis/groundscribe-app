import { describe, expect, it } from 'vitest';

import { anchorFromRange, extractAnnotations, locatePassage, resolveAnchor, type Anchor } from './anchors';
import { documentFromJSON } from './schema/schema';
import { bold, claim, comment, doc, paragraph, text } from './testing';
import type { NodeJSON } from './types';

const hardBreak: NodeJSON = { type: 'hardBreak' };

const article = (...first: NodeJSON[]) =>
  documentFromJSON(doc(paragraph('intro', ...first), paragraph('next', text('The old index passed 8 of 10.'))));

const original = article(text('6 of 10 tests passed. We moved on.'));
const anchor: Anchor = { blockId: 'intro', start: 0, end: 20, quote: '6 of 10 tests passed' };

describe('making an anchor', () => {
  it('records the block, the offsets in its text and the quoted text', () => {
    expect(anchorFromRange(original, 1, 21)).toEqual(anchor);
  });

  it('counts a hard break as one character of the block text', () => {
    const broken = article(text('one'), hardBreak, text('two'));
    expect(anchorFromRange(broken, 3, 7)).toEqual({ blockId: 'intro', start: 2, end: 6, quote: 'e\ntw' });
  });

  it('anchors a range that spans blocks by its part in the first block', () => {
    const made = anchorFromRange(original, 23, original.content.size);
    expect(made).toEqual({ blockId: 'intro', start: 22, end: 34, quote: 'We moved on.' });
  });

  it('anchors a range that starts at the very end of a block to the block that holds the selected text', () => {
    // 35 is the end of the first paragraph; the selected text is all in the second.
    expect(anchorFromRange(original, 35, 44)).toEqual({ blockId: 'next', start: 0, end: 7, quote: 'The old' });
  });

  it('skips empty blocks to the first one that has selected text', () => {
    const spaced = documentFromJSON(doc(paragraph('a', text('One')), paragraph('gap'), paragraph('b', text('Two'))));
    expect(anchorFromRange(spaced, 4, spaced.content.size)).toEqual({ blockId: 'b', start: 0, end: 3, quote: 'Two' });
  });

  it('anchors a range that covers no text as empty, in its first block', () => {
    const spaced = documentFromJSON(doc(paragraph('a', text('One')), paragraph('gap'), paragraph('b', text('Two'))));
    expect(anchorFromRange(spaced, 4, 7)).toEqual({ blockId: 'a', start: 3, end: 3, quote: '' });
  });

  it('anchors a caret at the end of a block in that block', () => {
    expect(anchorFromRange(original, 35, 35)).toEqual({ blockId: 'intro', start: 34, end: 34, quote: '' });
  });

  it('anchors a caret as an empty range', () => {
    expect(anchorFromRange(original, 5, 5)).toEqual({ blockId: 'intro', start: 4, end: 4, quote: '' });
  });

  it('has no anchor for a range that touches no text', () => {
    const rule = documentFromJSON(doc({ type: 'horizontalRule' }, paragraph('after', text('x'))));
    expect(anchorFromRange(rule, 0, 1)).toBeNull();
  });
});

describe('resolving an anchor', () => {
  it('resolves to the same range while the text is unchanged', () => {
    expect(resolveAnchor(original, anchor)).toEqual({ status: 'resolved', from: 1, to: 21, relocated: false });
  });

  it('follows the quote when text before it was added', () => {
    const moved = article(text('Last week, 6 of 10 tests passed. We moved on.'));
    expect(resolveAnchor(moved, anchor)).toEqual({ status: 'resolved', from: 12, to: 32, relocated: true });
  });

  it('is stale when the quoted text was edited', () => {
    const edited = article(text('9 of 10 tests passed. We moved on.'));
    expect(resolveAnchor(edited, anchor)).toEqual({ status: 'stale', reason: 'text-changed' });
  });

  it('is stale when the drifted quote occurs more than once', () => {
    const repeated = article(text('Twice: 6 of 10 tests passed, 6 of 10 tests passed.'));
    expect(resolveAnchor(repeated, anchor)).toEqual({ status: 'stale', reason: 'text-changed' });
  });

  it('is stale when its block was deleted', () => {
    const without = documentFromJSON(doc(paragraph('next', text('6 of 10 tests passed'))));
    expect(resolveAnchor(without, anchor)).toEqual({ status: 'stale', reason: 'block-missing' });
  });

  it('still resolves after the text was only reformatted', () => {
    const formatted = article(text('6 of 10', bold), text(' tests passed. We moved on.'));
    expect(resolveAnchor(formatted, anchor)).toMatchObject({ status: 'resolved', from: 1, to: 21 });
  });

  it('round-trips with making: an anchor made from a range resolves to that range', () => {
    const made = anchorFromRange(original, 9, 14);
    expect(made && resolveAnchor(original, made)).toMatchObject({ from: 9, to: 14 });
  });
});

describe('locating a passage', () => {
  it('is the recorded range while it still reads as the quote', () => {
    expect(locatePassage(original, anchor)).toEqual({ from: 1, to: 21 });
  });

  it('is the first place in the block when the text before it changed, even if the quote is repeated', () => {
    const repeated = article(text('Twice: 6 of 10 tests passed, 6 of 10 tests passed.'));
    expect(locatePassage(repeated, anchor)).toEqual({ from: 8, to: 28 });
  });

  it('keeps the recorded range when the quote is repeated and the range still reads as it', () => {
    const repeated = article(text('6 of 10 tests passed, 6 of 10 tests passed.'));
    expect(locatePassage(repeated, anchor)).toEqual({ from: 1, to: 21 });
  });

  it('is the one place in the article when the block no longer holds it', () => {
    const moved = documentFromJSON(doc(paragraph('first', text('Nothing here.')), paragraph('other', text('Now: 6 of 10 tests passed.'))));
    expect(locatePassage(moved, anchor)).toEqual({ from: 21, to: 41 });
  });

  it('is nowhere when the block no longer holds it and the article has it in two places', () => {
    const twice = documentFromJSON(doc(paragraph('first', text('Now: 6 of 10 tests passed.')), paragraph('other', text('Then: 6 of 10 tests passed.'))));
    expect(locatePassage(twice, anchor)).toBeNull();
    const sameBlock = documentFromJSON(doc(paragraph('other', text('6 of 10 tests passed, then 6 of 10 tests passed.'))));
    expect(locatePassage(sameBlock, anchor)).toBeNull();
  });

  it('is nowhere when no block holds the quote', () => {
    expect(locatePassage(article(text('9 of 10 tests passed.')), anchor)).toBeNull();
  });

  it('is nowhere for an empty quote', () => {
    expect(locatePassage(original, { ...anchor, quote: '', end: 0 })).toBeNull();
  });
});

describe('extracting annotations', () => {
  it('lists each annotation with its block, range and text', () => {
    const marked = article(text('6 of 10 tests passed', claim('c1')), text('. We moved on.'));
    expect(extractAnnotations(marked)).toEqual([
      { id: 'c1', kind: 'claim', blockId: 'intro', start: 0, end: 20, text: '6 of 10 tests passed' },
    ]);
  });

  it('joins a mark that formatting split into pieces', () => {
    const marked = article(text('6 of 10', claim('c1'), bold), text(' tests passed', claim('c1')), text('.'));
    expect(extractAnnotations(marked)).toEqual([
      { id: 'c1', kind: 'claim', blockId: 'intro', start: 0, end: 20, text: '6 of 10 tests passed' },
    ]);
  });

  it('joins a mark spread over blocks and places it at its first piece', () => {
    const spread = documentFromJSON(
      doc(paragraph('a', text('Keep '), text('this and', comment('m1'))), paragraph('b', text('that', comment('m1')), text(' too'))),
    );
    expect(extractAnnotations(spread)).toEqual([
      { id: 'm1', kind: 'comment', blockId: 'a', start: 5, end: 13, text: 'this andthat' },
    ]);
  });

  it('reports overlapping annotations separately, in order of first appearance', () => {
    const overlapping = article(
      text('6 of 10 ', comment('m1')),
      text('tests passed', comment('m1'), comment('m2'), claim('c1')),
      text('. We', comment('m2')),
    );
    expect(extractAnnotations(overlapping).map(({ id, start, end, text: quoted }) => [id, start, end, quoted])).toEqual([
      ['m1', 0, 20, '6 of 10 tests passed'],
      ['c1', 8, 20, 'tests passed'],
      ['m2', 8, 24, 'tests passed. We'],
    ]);
  });
});
