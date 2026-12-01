import { describe, expect, it, vi } from 'vitest';

import { anchorFromRange, commentRanges } from './anchors';
import { replaceAnchor, replaceProposal, replaceBlocks, replaceComment, scrollToProposal } from './commands';
import { presentProposals } from './plugins/proposalView';
import { annotatedText, blockIds, comment, createTestEditor, doc, paragraph, rangeOf, text } from './testing';

const article = () =>
  doc(
    paragraph('intro', text('We moved the suite. '), text('6 of 10 tests passed', comment('m1')), text('. A decent first result.')),
    paragraph('next', text('The old index passed 8 of 10.', comment('m2'))),
    paragraph('last', text('It was a long week.', comment('m2'))),
    paragraph('end', text('Nothing else.')),
  );

const anchorOf = (editor: ReturnType<typeof createTestEditor>, needle: string) => {
  const { from, to } = rangeOf(editor, needle);
  const anchor = anchorFromRange(editor.state.doc, from, to);
  if (!anchor) throw new Error('no anchor');
  return anchor;
};

const TWO_BLOCKS = 'The old index passed 8 of 10.\n\nIt was a long week.';

describe('an edit that holds a pipe table', () => {
  const pipeTable = '| Suite | Passed |\n| --- | --- |\n| v2 | 6 of 10 |';
  const asText = '| Suite | Passed | | --- | --- | | v2 | 6 of 10 |';
  const tablesIn = (editor: ReturnType<typeof createTestEditor>) => editor.state.doc.children.filter((node) => node.type.name === 'table').length;

  it('puts it in a range as text, since models do not write tables', () => {
    const editor = createTestEditor(article());
    expect(replaceAnchor(editor, anchorOf(editor, 'The old index passed 8 of 10.'), pipeTable)).toEqual({ status: 'replaced' });
    expect(tablesIn(editor)).toBe(0);
    expect(editor.state.doc.child(1).textContent).toBe(asText);
  });

  it('puts it in whole blocks as text in a paragraph', () => {
    const editor = createTestEditor(article());
    expect(replaceBlocks(editor, ['next', 'last'], TWO_BLOCKS, `Results:\n\n${pipeTable}`)).toEqual({ status: 'replaced' });
    expect(tablesIn(editor)).toBe(0);
    expect(editor.state.doc.children.map((node) => node.textContent).slice(1, 3)).toEqual(['Results:', asText]);
  });
});

describe('replaceBlocks', () => {
  it('replaces consecutive blocks with the blocks of the Markdown, in one step', () => {
    const editor = createTestEditor(article());
    const before = editor.getJSON();

    const result = replaceBlocks(editor, ['next', 'last'], TWO_BLOCKS, '## A better start\n\nOne paragraph instead.');

    expect(result).toEqual({ status: 'replaced' });
    const kinds = editor.state.doc.children.map((node) => `${node.type.name}:${node.textContent}`);
    expect(kinds).toEqual([
      'paragraph:We moved the suite. 6 of 10 tests passed. A decent first result.',
      'heading:A better start',
      'paragraph:One paragraph instead.',
      'paragraph:Nothing else.',
    ]);
    editor.commands.undo();
    expect(editor.getJSON()).toEqual(before);
  });

  it('keeps a comment that covered all of the replaced text on the new text', () => {
    const editor = createTestEditor(article());

    replaceBlocks(editor, ['next', 'last'], TWO_BLOCKS, 'Short.\n\nSweet.');

    expect(annotatedText(editor)).toEqual(['We moved the suite. ', '6 of 10 tests passed{m1}', '. A decent first result.', 'Short.{m2}', 'Sweet.{m2}', 'Nothing else.']);
  });

  it('keeps the comments the edit answers, although they covered only some of the text', () => {
    const editor = createTestEditor(article());

    replaceBlocks(editor, ['next', 'last'], TWO_BLOCKS, 'Short.', { keepComments: ['m1'] });

    expect(annotatedText(editor)).toContain('Short.{m2,m1}');
  });

  it('turns a heading and a paragraph into whatever the Markdown says, without keeping the old kinds', () => {
    const editor = createTestEditor(doc({ type: 'heading', attrs: { id: 'h', level: 2 }, content: [text('Old title')] }, paragraph('p', text('Body.'))));

    replaceBlocks(editor, ['h', 'p'], 'Old title\n\nBody.', 'Just a paragraph.');

    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['paragraph']);
  });

  it('leaves an empty paragraph when the Markdown is empty', () => {
    const editor = createTestEditor(article());

    expect(replaceBlocks(editor, ['next', 'last'], TWO_BLOCKS, '')).toEqual({ status: 'replaced' });
    expect(editor.state.doc.childCount).toBe(3);
    expect(editor.state.doc.child(1).textContent).toBe('');
  });

  it.each([
    ['a block that is gone', ['next', 'gone'], TWO_BLOCKS, 'block-missing'],
    ['blocks out of order', ['last', 'next'], TWO_BLOCKS, 'block-missing'],
    ['blocks that skip one', ['intro', 'last'], 'x', 'block-missing'],
    ['text that differs from the quote', ['next', 'last'], 'The old index passed 9 of 10.\n\nIt was a long week.', 'text-changed'],
  ] as const)('refuses %s and leaves the document alone', (_name, ids, quote, reason) => {
    const editor = createTestEditor(article());
    const before = editor.getJSON();

    expect(replaceBlocks(editor, ids, quote, 'Anything.')).toEqual({ status: 'stale', reason });
    expect(editor.getJSON()).toEqual(before);
  });

  it('refuses paragraphs in different list items, which are not next to each other', () => {
    const item = (id: string, value: string) => ({ type: 'listItem', content: [paragraph(id, text(value))] });
    const editor = createTestEditor(doc({ type: 'bulletList', content: [item('a', 'First'), item('b', 'Second')] }));

    expect(replaceBlocks(editor, ['a', 'b'], 'First\n\nSecond', 'Both.')).toEqual({ status: 'stale', reason: 'text-changed' });
  });

  it('is its own undo step even right after another replacement', () => {
    const editor = createTestEditor(article());
    replaceBlocks(editor, ['next', 'last'], TWO_BLOCKS, 'Short.');
    const afterFirst = editor.getJSON();

    replaceBlocks(editor, ['end'], 'Nothing else.', 'Something else.');
    editor.commands.undo();

    expect(editor.getJSON()).toEqual(afterFirst);
  });
});

describe('replaceAnchor with comments the edit answers', () => {
  it('leaves each of them on the new text', () => {
    const editor = createTestEditor(
      doc(paragraph('p', text('One ', comment('a')), text('two', comment('a'), comment('b')), text(' three', comment('b')))),
    );

    replaceAnchor(editor, { blockId: 'p', start: 0, end: 13, quote: 'One two three' }, 'Four', { keepComments: ['a', 'b'] });

    expect(annotatedText(editor)).toEqual(['Four{a,b}']);
  });

  it('is its own undo step even right after typing', () => {
    const editor = createTestEditor(article());
    editor.view.dispatch(editor.state.tr.insertText('Hi. ', 1));
    const typed = editor.getJSON();

    replaceAnchor(editor, anchorOf(editor, 'Nothing else.'), 'Something.');
    editor.commands.undo();

    expect(editor.getJSON()).toEqual(typed);
  });
});

describe('commentRanges', () => {
  it('returns the text the mark covers, one piece for each run in a block', () => {
    const editor = createTestEditor(article());

    const text = (ranges: ReturnType<typeof commentRanges>) => ranges.map(({ from, to }) => editor.state.doc.textBetween(from, to));
    expect(text(commentRanges(editor.state.doc, 'm1'))).toEqual(['6 of 10 tests passed']);
    expect(text(commentRanges(editor.state.doc, 'm2'))).toEqual(['The old index passed 8 of 10.', 'It was a long week.']);
    expect(commentRanges(editor.state.doc, 'none')).toEqual([]);
  });

  it('joins pieces of one run that formatting split', () => {
    const editor = createTestEditor(
      doc(paragraph('p', text('a ', comment('c')), text('b', comment('c'), { type: 'bold' }), text(' c', comment('c')))),
    );

    expect(commentRanges(editor.state.doc, 'c')).toHaveLength(1);
  });
});

describe('replaceComment', () => {
  it('replaces the text of a range the mark covers, if it is still what is expected', () => {
    const editor = createTestEditor(article());

    const result = replaceComment(editor, 'm1', 'only 6 of 10', { kind: 'range' }, '6 of 10 tests passed');

    expect(result).toEqual({ status: 'replaced' });
    expect(annotatedText(editor).slice(0, 3)).toEqual(['We moved the suite. ', 'only 6 of 10{m1}', '. A decent first result.']);
  });

  it('is one undo step', () => {
    const editor = createTestEditor(article());
    const before = editor.getJSON();

    replaceComment(editor, 'm1', 'only 6 of 10', { kind: 'range' }, '6 of 10 tests passed');
    editor.commands.undo();

    expect(editor.getJSON()).toEqual(before);
  });

  it('refuses when the covered text is not what is expected, so work done since is not overwritten', () => {
    const editor = createTestEditor(article());
    editor.view.dispatch(editor.state.tr.insertText('9', rangeOf(editor, '6 of 10').from, rangeOf(editor, '6 of 10').from + 1));
    const before = editor.getJSON();

    expect(replaceComment(editor, 'm1', 'x', { kind: 'range' }, '6 of 10 tests passed')).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(editor.getJSON()).toEqual(before);
  });

  it('refuses when the mark is gone', () => {
    const editor = createTestEditor(article());

    expect(replaceComment(editor, 'none', 'x', { kind: 'range' }, 'y')).toEqual({ status: 'stale', reason: 'block-missing' });
  });

  it('replaces the whole blocks the mark touches, which take back the ids they had', () => {
    const editor = createTestEditor(article());

    const result = replaceComment(editor, 'm2', TWO_BLOCKS, { kind: 'blocks', blockIds: ['old-1', 'old-2'], inPlace: false }, TWO_BLOCKS);

    expect(result).toEqual({ status: 'replaced' });
    expect(blockIds(editor)).toEqual(['intro', 'old-1', 'old-2', 'end']);
    expect(annotatedText(editor).slice(3, 5)).toEqual(['The old index passed 8 of 10.{m2}', 'It was a long week.{m2}']);
  });

  it('gives the blocks ids of their own when the count differs', () => {
    const editor = createTestEditor(article());

    replaceComment(editor, 'm2', 'Just one.', { kind: 'blocks', blockIds: ['old-1', 'old-2'], inPlace: false }, TWO_BLOCKS);

    expect(blockIds(editor)).toHaveLength(3);
    expect(blockIds(editor)).not.toContain('old-1');
  });

  it('refuses blocks whose text is not what is expected', () => {
    const editor = createTestEditor(article());

    expect(replaceComment(editor, 'm2', 'x', { kind: 'blocks', blockIds: [], inPlace: false }, 'Something else.')).toEqual({ status: 'stale', reason: 'text-changed' });
  });
});

describe('scrollToProposal', () => {
  it('scrolls a drawn proposal into view and says whether it is drawn', () => {
    const editor = createTestEditor(article());
    editor.view.dispatch(
      presentProposals(editor.state.tr, [
        { id: 'x-1', number: 1, target: { kind: 'range', anchor: anchorOf(editor, '6 of 10 tests passed'), code: false }, replacement: 'Six.', commentIds: [] },
      ]),
    );
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');

    expect(scrollToProposal(editor, 'x-1')).toBe(true);
    expect(scrolled.mock.contexts[0]).toHaveProperty('textContent', '6 of 10 tests passed');
    expect(scrollToProposal(editor, 'nope')).toBe(false);
  });
});

describe('replaceBlocks in place', () => {
  const item = (id: string, value: string, ...marks: ReturnType<typeof comment>[]) => ({ type: 'listItem', content: [paragraph(id, text(value, ...marks))] });
  const list = () =>
    doc(
      paragraph('intro', text('Before the list.', comment('m1'))),
      { type: 'bulletList', content: [item('a', 'First item', comment('m1')), item('b', 'Second item', comment('m1')), item('c', 'Third item')] },
      paragraph('end', text('After.')),
    );
  const options = { keepComments: ['m1'], inPlace: true };

  it('replaces the text of blocks in different list items, each where it stands, in one undo step', () => {
    const editor = createTestEditor(list());
    const before = editor.getJSON();

    const result = replaceBlocks(editor, ['a', 'b'], 'First item\n\nSecond item', 'First thing\n\nSecond thing', options);

    expect(result).toEqual({ status: 'replaced' });
    expect(editor.state.doc.child(1).childCount).toBe(3);
    expect(editor.state.doc.textBetween(0, editor.state.doc.content.size, '|')).toBe('Before the list.|First thing|Second thing|Third item|After.');
    expect(blockIds(editor)).toEqual(['intro', 'a', 'b', 'c', 'end']);
    editor.commands.undo();
    expect(editor.getJSON()).toEqual(before);
  });

  it('reaches from a paragraph into a list item, and keeps the kinds of the blocks and the comment on the new text', () => {
    const editor = createTestEditor(list());

    const result = replaceBlocks(editor, ['intro', 'a'], 'Before the list.\n\nFirst item', '## Heading words\n\nNew first', options);

    expect(result).toEqual({ status: 'replaced' });
    expect(editor.state.doc.firstChild?.type.name).toBe('paragraph');
    expect(annotatedText(editor).slice(0, 2)).toEqual(['Heading words{m1}', 'New first{m1}']);
  });

  it('refuses a replacement with another number of blocks than the blocks it replaces', () => {
    const editor = createTestEditor(list());
    const before = editor.getJSON();

    expect(replaceBlocks(editor, ['a', 'b'], 'First item\n\nSecond item', 'Only one.', options)).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(editor.getJSON()).toEqual(before);
  });

  it('is taken back the same way by the comment, with the text it covers', () => {
    const editor = createTestEditor(list());
    replaceBlocks(editor, ['a', 'b'], 'First item\n\nSecond item', 'First thing\n\nSecond thing', options);

    const result = replaceComment(editor, 'm1', 'Before the list.\n\nFirst item\n\nSecond item', { kind: 'blocks', blockIds: ['intro', 'a', 'b'], inPlace: true }, 'Before the list.\n\nFirst thing\n\nSecond thing');

    expect(result).toEqual({ status: 'replaced' });
    expect(editor.state.doc.textBetween(0, editor.state.doc.content.size, '|')).toBe('Before the list.|First item|Second item|Third item|After.');
    expect(editor.state.doc.child(1).childCount).toBe(3);
  });

  it('is still refused without the flag, since a replacement could not keep the list', () => {
    const editor = createTestEditor(list());

    expect(replaceBlocks(editor, ['a', 'b'], 'First item\n\nSecond item', 'One.\n\nTwo.', { keepComments: ['m1'] })).toEqual({ status: 'stale', reason: 'text-changed' });
  });
});

describe('replaceProposal', () => {
  const range = (anchor: { blockId: string; start: number; end: number; quote: string }, code = false) => ({ kind: 'range' as const, anchor, code });

  it('finds the text at the mark of the comment it answers, not at the offsets that were true when it was written', () => {
    const editor = createTestEditor(doc(paragraph('p', text('ab '), text('ab', { type: 'bold' }, comment('c1')), text(' ab end'))));
    editor.view.dispatch(editor.state.tr.delete(1, 4));

    const result = replaceProposal(editor, { target: range({ blockId: 'p', start: 3, end: 5, quote: 'ab' }), replacement: 'XY', commentIds: ['c1'] });

    expect(result).toEqual({ status: 'replaced' });
    expect(annotatedText(editor)).toEqual(['XY{c1}', ' ab end']);
  });

  it('refuses when the text under the mark is no longer the quote', () => {
    const editor = createTestEditor(doc(paragraph('p', text('Say ab now', comment('c1')))));

    expect(replaceProposal(editor, { target: range({ blockId: 'p', start: 4, end: 6, quote: 'ab' }), replacement: 'x', commentIds: ['c1'] })).toEqual({ status: 'stale', reason: 'text-changed' });
  });

  it('follows the anchor for a suggestion, which answers no comment', () => {
    const editor = createTestEditor(doc(paragraph('p', text('Say ab now'))));

    expect(replaceProposal(editor, { target: range({ blockId: 'p', start: 4, end: 6, quote: 'ab' }), replacement: 'cd', commentIds: [] })).toEqual({ status: 'replaced' });
    expect(editor.state.doc.textContent).toBe('Say cd now');
  });

  describe('in code', () => {
    const code = () => doc({ type: 'codeBlock', attrs: { id: 'c' }, content: [text('x = 1\ny = 2', comment('c1'))] });
    const whole = range({ blockId: 'c', start: 0, end: 11, quote: 'x = 1\ny = 2' }, true);

    it('inserts the replacement as the text it is, newlines and Markdown characters included, and keeps the comment on it', () => {
      const editor = createTestEditor(code());

      const result = replaceProposal(editor, { target: whole, replacement: 'x = 3\n\n# not a heading\n* nor a list', commentIds: ['c1'] });

      expect(result).toEqual({ status: 'replaced' });
      expect(editor.state.doc.firstChild?.type.name).toBe('codeBlock');
      expect(annotatedText(editor)).toEqual(['x = 3\n\n# not a heading\n* nor a list{c1}']);
    });

    it('is taken back as raw text too', () => {
      const editor = createTestEditor(code());
      replaceProposal(editor, { target: whole, replacement: 'x = 3', commentIds: ['c1'] });

      expect(replaceComment(editor, 'c1', 'x = 1\ny = 2', { kind: 'range' }, 'x = 3')).toEqual({ status: 'replaced' });
      expect(annotatedText(editor)).toEqual(['x = 1\ny = 2{c1}']);
    });

    it('is refused when the block is not code any more, or was not when the edit was written', () => {
      const editor = createTestEditor(code());

      expect(replaceProposal(editor, { target: { ...whole, code: false }, replacement: 'x', commentIds: ['c1'] })).toEqual({ status: 'stale', reason: 'text-changed' });
    });
  });

  it('refuses a replacement that does not read as one paragraph, instead of splitting the block', () => {
    const editor = createTestEditor(doc(paragraph('p', text('Hello world'))));
    const before = editor.getJSON();

    const result = replaceProposal(editor, { target: range({ blockId: 'p', start: 5, end: 6, quote: ' ' }), replacement: 'Title\n==', commentIds: [] });

    expect(result).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(editor.getJSON()).toEqual(before);
  });

  it('keeps the spaces at the ends of a replacement, which the Markdown parser alone would trim', () => {
    const editor = createTestEditor(doc(paragraph('p', text('Say'), text(' ab ', comment('c1')), text('now'))));

    const result = replaceProposal(editor, { target: range({ blockId: 'p', start: 3, end: 7, quote: ' ab ' }), replacement: ' **cd** ', commentIds: ['c1'] });

    expect(result).toEqual({ status: 'replaced' });
    expect(editor.state.doc.textContent).toBe('Say cd now');
    expect(annotatedText(editor)).toEqual(['Say', ' {c1}', 'cd{c1}', ' {c1}', 'now']);
  });

  it('puts back a passage with spaces at its ends exactly, when an accepted edit is taken back', () => {
    const editor = createTestEditor(doc(paragraph('p', text('Say'), text(' ab ', comment('c1')), text('now'))));
    replaceProposal(editor, { target: range({ blockId: 'p', start: 3, end: 7, quote: ' ab ' }), replacement: 'cd', commentIds: ['c1'] });

    expect(replaceComment(editor, 'c1', ' ab ', { kind: 'range' }, 'cd')).toEqual({ status: 'replaced' });
    expect(editor.state.doc.textContent).toBe('Say ab now');
  });

  it('removes the text for an empty replacement', () => {
    const editor = createTestEditor(doc(paragraph('p', text('Say ab now'))));

    expect(replaceProposal(editor, { target: range({ blockId: 'p', start: 3, end: 6, quote: ' ab' }), replacement: '', commentIds: [] })).toEqual({ status: 'replaced' });
    expect(editor.state.doc.textContent).toBe('Say now');
  });
});
