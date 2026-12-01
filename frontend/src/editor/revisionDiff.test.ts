import { describe, expect, it } from 'vitest';

import { compareDocuments } from './revisionDiff';
import { claim, comment, doc, paragraph, table, text } from './testing';
import { diffWords } from './wordDiff';
import type { DocumentJSON, NodeJSON } from './types';

const heading = (id: string, level: number, value: string): NodeJSON => ({ type: 'heading', attrs: { id, level }, content: [text(value)] });
const code = (id: string, value: string): NodeJSON => ({ type: 'codeBlock', attrs: { id, language: null }, content: [text(value)] });
const item = (...content: NodeJSON[]): NodeJSON => ({ type: 'listItem', content });
const bullets = (...items: NodeJSON[]): NodeJSON => ({ type: 'bulletList', content: items });
const numbered = (...items: NodeJSON[]): NodeJSON => ({ type: 'orderedList', attrs: { start: 1 }, content: items });
const quote = (...content: NodeJSON[]): NodeJSON => ({ type: 'blockquote', content });
const plain = (id: string, value: string) => paragraph(id, text(value));

const changes = (current: DocumentJSON, revised: DocumentJSON) => compareDocuments(current, revised).rows.map((row) => row.change);

describe('compareDocuments', () => {
  it('calls identical documents unchanged', () => {
    const article = doc(heading('h', 1, 'Title'), plain('a', 'One.'), plain('b', 'Two.'));
    const { counts, rows } = compareDocuments(article, article);
    expect(rows.map((row) => row.change)).toEqual(['unchanged', 'unchanged', 'unchanged']);
    expect(counts).toEqual({ unchanged: 3, moved: 0, rewritten: 0, added: 0, removed: 0 });
  });

  it('pairs a rewritten paragraph with its replacement and keeps the neighbours', () => {
    const current = doc(plain('a', 'One.'), plain('b', 'The pass rate looked fine.'), plain('c', 'Three.'));
    const revised = doc(plain('x', 'One.'), plain('y', 'The pass rate hid the failure.'), plain('z', 'Three.'));
    const alignment = compareDocuments(current, revised);
    expect(alignment.rows.map((row) => row.change)).toEqual(['unchanged', 'changed', 'unchanged']);
    expect(alignment.counts).toEqual({ unchanged: 2, moved: 0, rewritten: 1, added: 0, removed: 0 });
    expect(Object.fromEntries(alignment.kept)).toEqual({ 0: 0, 2: 2 });
  });

  it('gives the words of a rewritten paragraph', () => {
    const rows = compareDocuments(doc(plain('a', 'The pass rate looked fine.')), doc(plain('x', 'The pass rate hid the failure.'))).rows;
    expect(rows[0]).toMatchObject({ change: 'changed', format: false });
    const words = rows[0]?.change === 'changed' ? rows[0].words : [];
    expect(words.map(({ op }) => op)).toEqual(['equal', 'delete', 'insert']);
    expect(words[0]?.text).toBe('The pass rate ');
  });

  it('reports added and removed blocks', () => {
    const current = doc(plain('a', 'One.'), plain('b', 'Two.'));
    expect(changes(current, doc(plain('a', 'One.'), plain('b', 'Two.'), plain('c', 'Three.')))).toEqual(['unchanged', 'unchanged', 'added']);
    expect(changes(current, doc(plain('b', 'Two.')))).toEqual(['removed', 'unchanged']);
  });

  it('does not count empty paragraphs as changes', () => {
    const current = doc(plain('a', 'One.'), paragraph('gap'), plain('b', 'Two.'));
    const { counts } = compareDocuments(current, doc(plain('a', 'One.'), plain('b', 'Two.')));
    expect(counts).toEqual({ unchanged: 2, moved: 0, rewritten: 0, added: 0, removed: 0 });
  });

  it('compares empty documents', () => {
    const empty = doc(paragraph('e'));
    expect(compareDocuments(empty, empty).counts).toEqual({ unchanged: 0, moved: 0, rewritten: 0, added: 0, removed: 0 });
    expect(changes(empty, doc(plain('a', 'One.')))).toEqual(['added']);
    expect(changes(doc(plain('a', 'One.')), empty)).toEqual(['removed']);
  });

  it('sees a heading whose level changed as the same words in other formatting', () => {
    const rows = compareDocuments(doc(heading('h', 2, 'Method'), plain('a', 'One.')), doc(heading('h', 3, 'Method'), plain('a', 'One.'))).rows;
    expect(rows.map((row) => row.change)).toEqual(['changed', 'unchanged']);
    expect(rows[0]).toMatchObject({ format: true });
  });

  it('tells a paragraph from the same words in a list item', () => {
    const current = doc(plain('a', 'One.'));
    const revised = doc(bullets(item(plain('b', 'One.'))));
    const alignment = compareDocuments(current, revised);
    expect(alignment.rows.map((row) => row.change)).toEqual(['changed']);
    expect(alignment.rows[0]).toMatchObject({ format: true });
    expect(alignment.kept.size).toBe(0);
  });

  it('compares items of a list one by one', () => {
    const current = doc(bullets(item(plain('a', 'First.')), item(plain('b', 'Second.')), item(plain('c', 'Third.'))));
    const revised = doc(bullets(item(plain('a', 'First.')), item(plain('b', 'Second, reworded.')), item(plain('c', 'Third.'))));
    expect(changes(current, revised)).toEqual(['unchanged', 'changed', 'unchanged']);
  });

  it('compares nested lists and quotations by where the block sits', () => {
    const current = doc(bullets(item(plain('a', 'Outer.'), bullets(item(plain('b', 'Inner.'))))), quote(plain('q', 'Said.')));
    const flatter = doc(bullets(item(plain('a', 'Outer.')), item(plain('b', 'Inner.'))), quote(plain('q', 'Said.')));
    expect(changes(current, flatter)).toEqual(['unchanged', 'changed', 'unchanged']);
  });

  it('compares code exactly, and prose without regard to spacing', () => {
    const current = doc(code('c', 'a  =  1'), plain('p', 'Two   words.'));
    const spaced = doc(code('c', 'a = 1'), plain('p', 'Two words.'));
    expect(changes(current, spaced)).toEqual(['changed', 'unchanged']);
  });

  it('tells text with other formatting from the same text', () => {
    const current = doc(paragraph('a', text('Plain words.')));
    const bolded = doc(paragraph('a', { type: 'text', text: 'Plain words.', marks: [{ type: 'bold' }] }));
    expect(changes(current, bolded)).toEqual(['changed']);
  });

  it('ignores claim and comment marks when comparing', () => {
    const current = doc(paragraph('a', text('Sentence one.', claim('c1')), text(' Sentence two.', comment('m1'))));
    const revised = doc(plain('x', 'Sentence one. Sentence two.'));
    const alignment = compareDocuments(current, revised);
    expect(alignment.rows.map((row) => row.change)).toEqual(['unchanged']);
    expect(alignment.commentsLost).toEqual([]);
    expect(alignment.claimsLost).toEqual([]);
  });

  describe('moved blocks', () => {
    const current = doc(plain('a', 'Background.'), plain('b', 'Method.'), plain('c', 'Result.'), plain('d', 'Close.'));

    it('pairs a block that is in another place and unchanged', () => {
      const revised = doc(plain('c', 'Result.'), plain('a', 'Background.'), plain('b', 'Method.'), plain('d', 'Close.'));
      const alignment = compareDocuments(current, revised);
      expect(alignment.counts).toEqual({ unchanged: 3, moved: 1, rewritten: 0, added: 0, removed: 0 });
      const moved = alignment.rows.filter((row) => row.change === 'moved' || row.change === 'moved-away').map((row) => row.change);
      expect(moved).toEqual(['moved', 'moved-away']);
      expect(alignment.kept.size).toBe(4);
    });

    it('keeps every block of a pure reorder', () => {
      const reversed = doc(plain('d', 'Close.'), plain('c', 'Result.'), plain('b', 'Method.'), plain('a', 'Background.'));
      const alignment = compareDocuments(current, reversed);
      expect(alignment.kept.size).toBe(4);
      expect(alignment.counts.rewritten + alignment.counts.added + alignment.counts.removed).toBe(0);
      expect(alignment.counts.unchanged + alignment.counts.moved).toBe(4);
    });

    it('does not pair a block that moved and changed: the old one is gone and the new one is added', () => {
      const revised = doc(plain('c', 'Result, in short.'), plain('a', 'Background.'), plain('b', 'Method.'), plain('d', 'Close.'));
      const alignment = compareDocuments(current, revised);
      expect(alignment.counts).toEqual({ unchanged: 3, moved: 0, rewritten: 0, added: 1, removed: 1 });
      expect(alignment.kept.size).toBe(3);
    });

    it('pairs identical paragraphs one to one', () => {
      const twice = doc(plain('a', 'Same.'), plain('b', 'Other.'), plain('c', 'Same.'));
      const revised = doc(plain('x', 'Other.'), plain('y', 'Same.'), plain('z', 'Same.'));
      const alignment = compareDocuments(twice, revised);
      const from = [...alignment.kept.values()].sort();
      expect(new Set(from).size).toBe(from.length);
      expect(alignment.kept.size).toBe(3);
      expect(alignment.counts.added + alignment.counts.removed).toBe(0);
    });

    it('does not pair a block twice when the revision has fewer copies', () => {
      const twice = doc(plain('a', 'Same.'), plain('b', 'Other.'), plain('c', 'Same.'));
      const revised = doc(plain('x', 'Other.'), plain('y', 'Same.'));
      const alignment = compareDocuments(twice, revised);
      expect(alignment.kept.size).toBe(2);
      expect(alignment.counts.removed).toBe(1);
    });

    it('moves items inside a list and whole lists', () => {
      const lists = doc(bullets(item(plain('a', 'One.')), item(plain('b', 'Two.'))), numbered(item(plain('c', 'Step.'))), plain('d', 'End.'));
      const reordered = doc(numbered(item(plain('c', 'Step.'))), bullets(item(plain('b', 'Two.')), item(plain('a', 'One.'))), plain('d', 'End.'));
      const alignment = compareDocuments(lists, reordered);
      expect(alignment.kept.size).toBe(4);
      expect(alignment.counts.moved).toBeGreaterThan(0);
      expect(alignment.counts.rewritten + alignment.counts.added + alignment.counts.removed).toBe(0);
    });
  });

  describe('what is lost', () => {
    it('lists the comments and claims with no text left in a kept block', () => {
      const current = doc(
        paragraph('a', text('Kept.', comment('m1'))),
        paragraph('b', text('Old words.', comment('m2'), claim('c2'))),
        paragraph('c', text('One ', comment('m3')), text('across.')),
        paragraph('d', text('Across ', comment('m3')), text('again.')),
      );
      const revised = doc(plain('a', 'Kept.'), plain('b', 'New words.'), plain('c', 'One across.'), plain('d', 'Across again.'));
      const alignment = compareDocuments(current, revised);
      expect(alignment.commentsLost).toEqual(['m2']);
      expect(alignment.claimsLost).toEqual(['c2']);
    });
  });
});

describe('compareDocuments with a table', () => {
  const results = (id: string, attrs: Record<string, unknown> = {}) => table(id, ['Suite', 'Passed'], [['v2', '6 of 10']], attrs);
  /** The same table with a comment on the text of its last cell. */
  const commented = (id: string): NodeJSON => {
    const row: NodeJSON = {
      type: 'tableRow',
      content: [
        { type: 'tableCell', attrs: { id: `${id}c0` }, content: [text('v2')] },
        { type: 'tableCell', attrs: { id: `${id}c1` }, content: [text('6 of 10', comment('m1'))] },
      ],
    };
    return { ...results(id), content: [...(results(id).content ?? []).slice(0, 1), row] };
  };

  it('takes a table as one block, whatever its ids, link and alignments', () => {
    const origin = { sourceId: 's', sourceRevision: 1, table: 0, columns: ['Suite', 'Passed'], rows: [2] };
    const alignment = compareDocuments(doc(plain('a', 'One.'), results('t', { origin, align: ['left', null] })), doc(plain('x', 'One.'), results('u')));
    expect(alignment.rows.map((row) => row.change)).toEqual(['unchanged', 'unchanged']);
    expect(alignment.after[1]).toMatchObject({ kind: 'table', text: 'Suite | Passed\nv2 | 6 of 10', depth: 0 });
  });

  it('calls a table whose cells differ rewritten', () => {
    expect(changes(doc(results('t')), doc(table('u', ['Suite', 'Passed'], [['v2', '7 of 10']])))).toEqual(['changed']);
  });

  it('reads a table that has the text of a paragraph as the paragraph rewritten as another kind of block', () => {
    expect(compareDocuments(doc(table('t', ['A'])), doc(plain('a', 'A'))).rows[0]).toMatchObject({ change: 'changed', format: true });
  });

  it('counts the comments on the cells of a table that is gone as lost, and those of one that is kept as kept', () => {
    expect(compareDocuments(doc(plain('a', 'One.'), commented('t')), doc(plain('a', 'One.'))).commentsLost).toEqual(['m1']);
    expect(compareDocuments(doc(commented('t')), doc(results('u'))).commentsLost).toEqual([]);
  });
});

describe('diffWords', () => {
  it('has no segment for no text, and one for equal text', () => {
    expect(diffWords('', '')).toEqual([]);
    expect(diffWords('same words', 'same words')).toEqual([{ op: 'equal', text: 'same words' }]);
  });

  it('puts the spacing with the word before it', () => {
    expect(diffWords('a b c', 'a x c')).toEqual([
      { op: 'equal', text: 'a ' },
      { op: 'delete', text: 'b ' },
      { op: 'insert', text: 'x ' },
      { op: 'equal', text: 'c' },
    ]);
  });

  it('reads back as both texts', () => {
    const segments = diffWords('the quick brown fox', 'the slow brown dog jumps');
    expect(segments.filter(({ op }) => op !== 'insert').map(({ text: value }) => value).join('')).toBe('the quick brown fox');
    expect(segments.filter(({ op }) => op !== 'delete').map(({ text: value }) => value).join('')).toBe('the slow brown dog jumps');
  });

  it('compares a very long text as two wholes', () => {
    const long = Array.from({ length: 800 }, (_, index) => `w${index}`).join(' ');
    expect(diffWords(long, `${long} more`)).toHaveLength(2);
  });
});
