import { describe, expect, it } from 'vitest';

import { bold, claim, doc, paragraph, text } from '../testing';
import type { DocumentJSON, MarkJSON, NodeJSON } from '../types';
import { countTodoMarkers, documentToMarkdown, markdownToDocument } from './index';
import { comparable } from './testing';

const code: MarkJSON = { type: 'code' };
const link = (href: string): MarkJSON => ({ type: 'link', attrs: { href } });
const hardBreak: NodeJSON = { type: 'hardBreak' };
const item = (...content: NodeJSON[]): NodeJSON => ({ type: 'listItem', content });
const bullets = (...content: NodeJSON[]): NodeJSON => ({ type: 'bulletList', content });
const quote = (...content: NodeJSON[]): NodeJSON => ({ type: 'blockquote', content });
const p = (...content: NodeJSON[]) => paragraph('p', ...content);

const without = (document: DocumentJSON) => documentToMarkdown(document, { includeTodos: false });

describe('leaving bracketed TODO markers out of an export', () => {
  it('removes a marker at the end of a paragraph with the space before it', () => {
    expect(without(doc(p(text('The pass rate fell. [TODO: add the chunk size]'))))).toBe('The pass rate fell.\n');
  });

  it('removes a marker in the middle of a sentence, so that no double space is left', () => {
    expect(without(doc(p(text('The pass rate [TODO: say how much] fell.'))))).toBe('The pass rate fell.\n');
  });

  it('removes a marker at the start of a paragraph with the space after it', () => {
    expect(without(doc(p(text('[TODO: lead] The pass rate fell.'))))).toBe('The pass rate fell.\n');
  });

  it('removes several markers, and a marker whose text has formatting or brackets inside', () => {
    const marked = p(text('One [TODO: a '), text('bold', bold), text(' [nested] bit] two [TODO: b] three.'));

    expect(without(doc(marked))).toBe('One two three.\n');
  });

  it('removes a paragraph that held nothing else, like an empty line', () => {
    expect(without(doc(p(text('Kept.')), paragraph('q', text('[TODO: the whole point]')), paragraph('r', text('Also kept.'))))).toBe('Kept.\n\nAlso kept.\n');
  });

  it('removes the line of a paragraph that held nothing else, and keeps the others', () => {
    expect(without(doc(p(text('First.'), hardBreak, text('[TODO: x]'), hardBreak, text('Last.'))))).toBe('First.\\\nLast.\n');
  });

  it('removes them in list items and quotations, and drops what is left empty', () => {
    const document = doc(
      bullets(item(paragraph('a', text('Kept [TODO: x]'))), item(paragraph('b', text('[TODO: only this]')))),
      quote(paragraph('c', text('[TODO: quoted]'))),
    );

    expect(without(document)).toBe('- Kept\n');
  });

  it('keeps the formatting and the marks of the text around a marker', () => {
    const marked = p(text('The '), text('rate [TODO: x]', bold, claim('c1')), text(' fell.'));

    expect(without(doc(marked))).toBe('The **rate** fell.\n');
  });

  it('leaves alone a bracket that never closes, text that is not upper case, and a marker in code, in a link or in a heading', () => {
    const kept = doc(
      p(text('An open [TODO: bracket and nothing more')),
      p(text('Lower [todo: case] and [TODO without colon].')),
      p(text('In code '), text('[TODO: x]', code), text('.')),
      p(text('See '), text('[TODO: x]', link('https://example.com/a')), text('.')),
      { type: 'heading', attrs: { id: 'h', level: 2 }, content: [text('A [TODO: heading] stays')] },
    );

    expect(without(kept)).toBe(documentToMarkdown(kept));
  });

  it('still removes marker lines as before', () => {
    expect(without(doc(p(text('Kept.')), paragraph('q', text('TODO: later')), paragraph('r', text('Kept [TODO: too].'))))).toBe('Kept.\n\nKept.\n');
  });

  it('counts a marker for each marker line and each bracketed marker in paragraphs only', () => {
    const document = doc(
      p(text('A [TODO: one] and [TODO: two].')),
      paragraph('q', text('TODO: three [TODO: not counted twice]')),
      bullets(item(paragraph('r', text('[TODO: four]')))),
      { type: 'heading', attrs: { id: 'h', level: 2 }, content: [text('[TODO: not in a heading]')] },
      p(text('In code '), text('[TODO: x]', code)),
    );

    expect(countTodoMarkers(document)).toBe(4);
    expect(countTodoMarkers(doc(p(text('None here.'))))).toBe(0);
  });
});

describe('writing bracketed TODO markers when they are kept', () => {
  const read = (markdown: string) => comparable(markdownToDocument(markdown));

  it.each([
    ['at the end of a sentence', 'The pass rate fell. [TODO: add the chunk size]', 'The pass rate fell. [TODO: add the chunk size]\n'],
    ['in the middle', 'A [TODO: x] fact.', 'A [TODO: x] fact.\n'],
    ['with punctuation after it', 'See [TODO: x], [TODO: y].', 'See [TODO: x], [TODO: y].\n'],
  ])('writes a marker %s as it stands, and it reads back the same', (_name, value, markdown) => {
    const document = doc(p(text(value)));

    expect(documentToMarkdown(document)).toBe(markdown);
    expect(read(markdown)).toEqual(comparable(document));
  });

  it.each([
    ['a link address', '[TODO: a](b)', '\\[TODO: a\\](b)'],
    ['a reference', '[TODO: a][b]', '\\[TODO: a\\]\\[b\\]'],
    ['a definition', '[TODO: a]: b', '\\[TODO: a\\]: b'],
    ['an image', '![TODO: a]', '!\\[TODO: a\\]'],
    ['another bracket inside', '[TODO: a [b] c]', '\\[TODO: a \\[b\\] c\\]'],
    ['a bracket that is not closed', '[TODO: a', '\\[TODO: a'],
  ])('keeps the brackets escaped where %s could change what it means', (_name, value, markdown) => {
    const document = doc(p(text(value)));

    expect(documentToMarkdown(document)).toBe(`${markdown}\n`);
    expect(read(`${markdown}\n`)).toEqual(comparable(document));
  });

  it('keeps them escaped inside the text of a link, and next to a footnote reference', () => {
    const linked = doc(p(text('[TODO: x]', link('https://example.com'))));
    const cited = doc(p(text('A [TODO: x]', claim('c1'))));

    expect(documentToMarkdown(linked)).toBe('[\\[TODO: x\\]](https://example.com)\n');
    expect(documentToMarkdown(cited, { footnotes: { c1: 'n' } })).toBe('A \\[TODO: x\\][^1]\n\n[^1]: n\n');
  });

  it('writes the text of a marker as it does other text: characters that mean something are still escaped', () => {
    const document = doc(p(text('[TODO: use *stars* and a_b]')));

    expect(documentToMarkdown(document)).toBe('[TODO: use \\*stars\\* and a_b]\n');
    expect(read('[TODO: use \\*stars\\* and a_b]\n')).toEqual(comparable(document));
  });
});
