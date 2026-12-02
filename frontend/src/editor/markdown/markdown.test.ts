import { describe, expect, it } from 'vitest';

import { bold, claim, comment, doc, paragraph, table, text } from '../testing';
import type { DocumentJSON, MarkJSON, NodeJSON } from '../types';
import { documentToMarkdown, markdownToDocument, splitEdgeSpaces } from './index';
import { comparable } from './testing';

const italic: MarkJSON = { type: 'italic' };
const code: MarkJSON = { type: 'code' };
const link = (href: string): MarkJSON => ({ type: 'link', attrs: { href } });
const hardBreak: NodeJSON = { type: 'hardBreak' };
const p = (...content: NodeJSON[]) => paragraph('p', ...content);
const heading = (level: number, ...content: NodeJSON[]): NodeJSON => ({ type: 'heading', attrs: { id: 'h', level }, content });
const codeBlock = (language: string | null, value: string): NodeJSON => ({
  type: 'codeBlock',
  attrs: { id: 'c', language },
  content: value === '' ? [] : [text(value)],
});
const item = (...content: NodeJSON[]): NodeJSON => ({ type: 'listItem', content });
const bullets = (...content: NodeJSON[]): NodeJSON => ({ type: 'bulletList', content });
const numbered = (start: number, ...content: NodeJSON[]): NodeJSON => ({ type: 'orderedList', attrs: { start }, content });
const quote = (...content: NodeJSON[]): NodeJSON => ({ type: 'blockquote', content });

/** Exports, checks the Markdown, and checks that it reads back as the same document. */
function expectMarkdown(document: DocumentJSON, markdown: string): void {
  expect(documentToMarkdown(document)).toBe(markdown);
  expect(comparable(markdownToDocument(markdown))).toEqual(comparable(document));
}

/** For text whose exact escaping is not the point: it must read back unchanged. */
function expectRoundTrip(document: DocumentJSON): void {
  expect(comparable(markdownToDocument(documentToMarkdown(document)))).toEqual(comparable(document));
}

describe('the Markdown mapping', () => {
  it('writes each block type in its usual form', () => {
    expectMarkdown(
      doc(
        heading(1, text('Title')),
        p(text('A paragraph.')),
        heading(2, text('Section')),
        heading(3, text('Subsection')),
        quote(p(text('Quoted.'))),
        codeBlock('ts', 'const a = 1;\n\nreturn a;'),
        codeBlock(null, ''),
        { type: 'horizontalRule' },
        p(text('The end.')),
      ),
      '# Title\n\nA paragraph.\n\n## Section\n\n### Subsection\n\n> Quoted.\n\n```ts\nconst a = 1;\n\nreturn a;\n```\n\n```\n```\n\n---\n\nThe end.\n',
    );
  });

  it('writes each mark in its usual form', () => {
    expectMarkdown(
      doc(
        p(
          text('bold', bold),
          text(' and '),
          text('italic', italic),
          text(' and '),
          text('both', bold, italic),
          text(' and '),
          text('code', code),
          text(' and '),
          text('a link', link('https://example.com/page')),
          text('.'),
        ),
      ),
      '**bold** and _italic_ and **_both_** and `code` and [a link](https://example.com/page).\n',
    );
  });

  it('writes a hard break as a backslash at the end of the line', () => {
    expectMarkdown(doc(p(text('one'), hardBreak, text('two'))), 'one\\\ntwo\n');
  });

  it('writes tight lists for simple items and nests by the width of the marker', () => {
    expectMarkdown(
      doc(bullets(item(p(text('one')), bullets(item(p(text('nested'))))), item(p(text('two')))), numbered(9, item(p(text('nine'))), item(p(text('ten')), p(text('more'))))),
      '- one\n  - nested\n- two\n\n9. nine\n\n10. ten\n\n    more\n',
    );
  });

  it('keeps formatting that changes inside a link in one link', () => {
    expectMarkdown(
      doc(p(text('see ', link('https://example.com')), text('this', bold, link('https://example.com')))),
      '[see **this**](https://example.com)\n',
    );
  });

  it('gives an empty document as an empty file and reads it back', () => {
    expectMarkdown(doc({ type: 'paragraph', attrs: { id: 'p' } }), '');
  });

  it('never writes annotation marks or block ids', () => {
    const annotated = doc(paragraph('block-id-1', text('claimed', claim('claim-id-1'), comment('comment-id-1')), text(' text')));
    expect(documentToMarkdown(annotated)).toBe('claimed text\n');
  });
});

describe('escaping', () => {
  it.each([
    ['literal asterisks', 'a * b *c* **d**', 'a \\* b \\*c\\* \\*\\*d\\*\\*\n'],
    ['literal underscores at word edges', '_a_ __b__', '\\_a\\_ \\_\\_b\\_\\_\n'],
    ['underscores inside words, left as they are', 'eval_run_notes.md', 'eval_run_notes.md\n'],
    ['a leading hash', '# not a heading', '\\# not a heading\n'],
    ['hashes that start nothing', 'C# and #1 and a#b', 'C# and #1 and a#b\n'],
    ['backticks', 'use `code` here', 'use \\`code\\` here\n'],
    ['a leading number with a dot', '1. not a list', '1\\. not a list\n'],
    ['a leading number with a parenthesis', '12) not a list', '12\\) not a list\n'],
    ['a year at the start of a sentence, left as it is', '2024.5 was the score', '2024.5 was the score\n'],
    ['a leading greater-than sign', '> not a quote', '\\> not a quote\n'],
    ['a leading dash or plus', '- not a list', '\\- not a list\n'],
    ['a line of dashes', '---', '\\---\n'],
    ['a line of equals signs', '===', '\\===\n'],
    ['a leading tilde fence', '~~~ not code', '\\~~~ not code\n'],
    ['square brackets and a would-be link', '[text](https://example.com)', '\\[text\\](https://example.com)\n'],
    ['an angle bracket', 'a <b> c', 'a \\<b> c\n'],
    ['a character reference', 'AT&T and &amp; and &#x41;', 'AT&T and \\&amp; and \\&#x41;\n'],
    ['a backslash', 'C:\\temp\\*', 'C:\\\\temp\\\\\\*\n'],
    ['leading and trailing spaces', '  padded  ', '&#x20; padded &#x20;\n'],
  ])('keeps %s as text', (_name, value, markdown) => {
    expectMarkdown(doc(p(text(value))), markdown);
  });

  it('escapes at the start of every line of a paragraph, not only the first', () => {
    expectMarkdown(doc(p(text('intro'), hardBreak, text('# two'), hardBreak, text('- three'))), 'intro\\\n\\# two\\\n\\- three\n');
  });

  it('keeps block syntax as text inside list items and quotations', () => {
    expectMarkdown(doc(bullets(item(p(text('- nested?')))), quote(p(text('> deeper?')))), '- \\- nested?\n\n> \\> deeper?\n');
  });

  it('keeps a closing run of hashes in a heading', () => {
    expectMarkdown(doc(heading(2, text('C #'))), '## C \\#\n');
  });

  it('writes a heading on one line, a line end in its text becoming a space', () => {
    expect(documentToMarkdown(doc(heading(2, text('First\nsecond'))))).toBe('## First second\n');
  });

  it.each([0, -3, 2.5])('starts an ordered list whose start is %s at 1', (start) => {
    expect(documentToMarkdown(doc(numbered(start, item(p(text('a'))), item(p(text('b'))))))).toBe('1. a\n2. b\n');
  });

  it('keeps the start of an ordered list that is a whole number from 1', () => {
    expect(documentToMarkdown(doc(numbered(7, item(p(text('a'))))))).toBe('7. a\n');
  });

  it.each([
    ['a language', 'python', '```python\nx\n```\n'],
    ['a language with a space', 'c sharp', '```\nx\n```\n'],
    ['a language with a tab', 'c\tsharp', '```\nx\n```\n'],
    ['a language with a backtick', 'c`sharp', '```\nx\n```\n'],
    ['a language with a pipe', '||', '```\nx\n```\n'],
  ])('writes a code block with %s as the Markdown that reads back as the code', (_name, language, markdown) => {
    expect(documentToMarkdown(doc(codeBlock(language, 'x')))).toBe(markdown);
  });

  it('keeps emphasis that ends in a space or meets a letter', () => {
    expectRoundTrip(doc(p(text('bold ', bold), text('then'), text(' italic', italic), text('end'))));
    expectRoundTrip(doc(p(text('"quoted"', bold), text('word'), text('(x)', italic), text('y'))));
    expectRoundTrip(doc(p(text('in'), text('tra', italic), text('word'))));
  });

  it('keeps marks that overlap without nesting', () => {
    expectRoundTrip(doc(p(text('a', bold), text('b', bold, italic), text('c', italic))));
    expectRoundTrip(doc(p(text('a', italic), text('b', bold, italic), text('c', bold), text('d', code, bold))));
  });

  it('keeps inline code containing backticks and edge spaces', () => {
    expectMarkdown(doc(p(text('a `b` c', code))), '``a `b` c``\n');
    expectMarkdown(doc(p(text('`edge', code))), '`` `edge ``\n');
    expectMarkdown(doc(p(text(' padded ', code))), '`  padded  `\n');
    expectRoundTrip(doc(p(text('``', code), text(' '), text('   ', code))));
  });

  it('writes a fence longer than any fence inside the code', () => {
    expectMarkdown(doc(codeBlock('md', '```js\ncode\n```\n````')), '`````md\n```js\ncode\n```\n````\n`````\n');
  });

  it('keeps blank lines and indentation in code, also inside a list and a quotation', () => {
    expectRoundTrip(doc(bullets(item(p(text('item')), codeBlock(null, '  indented\n\n\ttabbed\n'))), quote(codeBlock('py', '\n\nx\n'))));
  });

  it('keeps links with parentheses, brackets and angle brackets', () => {
    expectMarkdown(
      doc(p(text('wiki [1]', link('https://example.com/a_(b)')))),
      '[wiki \\[1\\]](https://example.com/a_\\(b\\))\n',
    );
    expectRoundTrip(doc(p(text('x', link('https://example.com/?a=<1>&b=2&amp;c=\\d')))));
    expectRoundTrip(doc(p(text('mail', link('mailto:writer@example.com')))));
  });

  it('keeps an exclamation mark before a link from becoming an image', () => {
    expectMarkdown(doc(p(text('Look!'), text('here', link('https://example.com')))), 'Look\\![here](https://example.com)\n');
  });

  it('keeps nested lists of both kinds, with several blocks per item', () => {
    expectRoundTrip(
      doc(
        bullets(
          item(p(text('a')), numbered(3, item(p(text('b')), quote(p(text('c')))), item(p(text('d')))), p(text('e'))),
          item(p(text('f')), bullets(item(p(text('g')), bullets(item(p(text('h'))))))),
        ),
      ),
    );
  });

  it('keeps two lists of the same kind apart', () => {
    expectMarkdown(doc(bullets(item(p(text('a')))), bullets(item(p(text('b')))), numbered(1, item(p(text('c')))), numbered(1, item(p(text('d'))))), '- a\n\n* b\n\n1. c\n\n1) d\n');
  });

  it('keeps empty list items, and items that open with something other than a paragraph', () => {
    const empty: NodeJSON = { type: 'paragraph', attrs: { id: 'e' } };
    expectMarkdown(doc(bullets(item(empty), item(empty, bullets(item(empty, bullets(item(empty))))), item(empty, { type: 'horizontalRule' }))), '-\n\n- * -\n\n- ___\n');
    expectRoundTrip(doc(numbered(1, item(empty, heading(2, text('h'))), item(empty, codeBlock(null, 'x')))));
  });
});

describe('tables', () => {
  const grid = (header: readonly string[], rows: readonly (readonly string[])[], attrs: Record<string, unknown> = {}) => table('t', header, rows, attrs);

  it('writes a header row, a delimiter row that holds the alignments, and a row for each data row', () => {
    expectMarkdown(
      doc(p(text('Before.')), grid(['A', 'B', 'C', 'D'], [['1', '2', '3', '4']], { align: ['left', 'center', 'right', null] }), p(text('After.'))),
      'Before.\n\n| A | B | C | D |\n| :--- | :---: | ---: | --- |\n| 1 | 2 | 3 | 4 |\n\nAfter.\n',
    );
  });

  it('writes a header row alone as a table, and an empty cell as nothing between its pipes', () => {
    expectMarkdown(doc(grid(['Open questions'], [])), '| Open questions |\n| --- |\n');
    expectMarkdown(doc(grid(['A', 'B'], [['', 'x'], ['y', '']])), '| A | B |\n| --- | --- |\n|  | x |\n| y |  |\n');
  });

  it('writes the marks of a cell, and every pipe in it as \\|, in a code span too', () => {
    const cell = (type: string, ...content: NodeJSON[]): NodeJSON => ({ type, attrs: { id: type }, content });
    const marked = doc({
      type: 'table',
      attrs: { id: 't', align: [null, null], origin: null },
      content: [
        { type: 'tableRow', content: [cell('tableHeader', text('Name', bold)), cell('tableHeader', text('a | b'))] },
        {
          type: 'tableRow',
          content: [
            cell('tableCell', text('run '), text('x | y', code), text(' see '), text('the log', link('https://example.com/log'))),
            cell('tableCell', text('slanted', italic), text(' \\ done')),
          ],
        },
      ],
    });
    expectMarkdown(marked, '| **Name** | a \\| b |\n| --- | --- |\n| run `x \\| y` see [the log](https://example.com/log) | _slanted_ \\\\ done |\n');
  });

  it('writes a cell that begins like a block as it is, and reads it back as a cell', () => {
    expectMarkdown(doc(grid(['- item', '# not a heading'], [['1. one', '> quote']])), '| - item | # not a heading |\n| --- | --- |\n| 1. one | > quote |\n');
  });

  it('does not write the link to a source, the ids, or the comments on a table, unless comments are asked for', () => {
    const linked = grid(['A'], [['x']], { origin: { sourceId: 's1', sourceRevision: 1, table: 0, columns: ['A'], rows: [1] } });
    expect(documentToMarkdown(doc(linked))).toBe('| A |\n| --- |\n| x |\n');
    expect(comparable(markdownToDocument(documentToMarkdown(doc(linked))))).toEqual(comparable(doc(grid(['A'], [['x']]))));
  });

  it('writes the comments on its cells after the table', () => {
    const commented = doc(
      p(text('Intro.')),
      {
        type: 'table',
        attrs: { id: 't', align: [null], origin: null },
        content: [
          { type: 'tableRow', content: [{ type: 'tableHeader', attrs: { id: 'h' }, content: [text('A')] }] },
          { type: 'tableRow', content: [{ type: 'tableCell', attrs: { id: 'c' }, content: [text('x', comment('m1'))] }] },
        ],
      },
      p(text('End.')),
    );
    expect(documentToMarkdown(commented, { comments: { m1: 'Check the figure.' } })).toBe(
      'Intro.\n\n| A |\n| --- |\n| x |\n\n<!-- Comment: Check the figure. -->\n\nEnd.\n',
    );
  });

  it('keeps a table when TODO markers are dropped', () => {
    expect(documentToMarkdown(doc(grid(['TODO: name'], [['TODO: value']])), { includeTodos: false })).toBe('| TODO: name |\n| --- |\n| TODO: value |\n');
  });

  it('reads a pipe table at the top level as a table, with its alignments and no link', () => {
    const imported = markdownToDocument('Intro\n\n| Suite | Passed |\n|:--|--:|\n| v2 | 6 of 10 |\n');
    expect(imported.content.map((node) => node.type)).toEqual(['paragraph', 'table']);
    expect(imported.content[1]?.attrs).toMatchObject({ align: ['left', 'right'], origin: null });
    expect(comparable(imported)).toEqual(comparable(doc(p(text('Intro')), grid(['Suite', 'Passed'], [['v2', '6 of 10']], { align: ['left', 'right'] }))));
  });

  it('reads a table without outer pipes, directly after a line of text', () => {
    const imported = markdownToDocument('Results:\nA | B\n--|--\n1 | 2\n');
    expect(imported.content.map((node) => node.type)).toEqual(['paragraph', 'table']);
  });

  it('fills up a short row, cuts a long one, and reads an escaped pipe as a pipe', () => {
    const imported = markdownToDocument('| A | B |\n| --- | --- |\n| 1 |\n| 2 | x \\| y | extra |\n');
    expect(comparable(imported)).toEqual(comparable(doc(grid(['A', 'B'], [['1', ''], ['2', 'x | y']]))));
  });

  it('reads the inline Markdown of a cell with the same rules as a paragraph, and no break, image or HTML', () => {
    const imported = markdownToDocument('| A |\n| --- |\n| **b** `c` [d](https://example.com) ![e](f.png) <i>g</i> |\n');
    const [, row] = imported.content[0]?.content ?? [];
    const cell = row?.content?.[0];
    expect(cell?.content?.map((node) => node.text)).toEqual(['b', ' ', 'c', ' ', 'd', ' ![e](f.png) <i>g</i>']);
    expect(JSON.stringify(cell)).not.toContain('hardBreak');
  });

  it('keeps a pipe table as visible text when it is the Markdown of a model, which does not write tables', () => {
    const answer = 'Results:\n\n| Suite | Passed |\n| --- | --- |\n| v2 | 6 of 10 |\n';
    expect(markdownToDocument(answer).content.map((node) => node.type)).toEqual(['paragraph', 'table']);

    const read = markdownToDocument(answer, { readTables: false });
    expect(read.content.map((node) => node.type)).toEqual(['paragraph', 'paragraph']);
    expect(JSON.stringify(read)).toContain('| Suite | Passed | | --- | --- | | v2 | 6 of 10 |');
    expect(JSON.stringify(read)).not.toContain('"table');
  });

  it('keeps a pipe with a backslash right before it in its cell, as the server reads a source (test_sources_pipe_tables.py)', () => {
    const imported = markdownToDocument('| a | b |\n| - | - |\n| x\\\\|y | z |\n');
    const cells = (imported.content[0]?.content?.[1]?.content ?? []).map((cell) => cell.content?.map((node) => node.text).join(''));
    expect(cells).toEqual(['x|y', 'z']);
  });

  it('does not take a pipe in a paragraph that is not a table for one', () => {
    expect(markdownToDocument('a | b\n\nc | d\n').content.map((node) => node.type)).toEqual(['paragraph', 'paragraph']);
  });
});

describe('splitEdgeSpaces', () => {
  it('splits off the spaces at both ends, and only spaces', () => {
    expect(splitEdgeSpaces('  a b \n ')).toEqual({ before: '  ', core: 'a b \n', after: ' ' });
    expect(splitEdgeSpaces('x')).toEqual({ before: '', core: 'x', after: '' });
    expect(splitEdgeSpaces('   ')).toEqual({ before: '   ', core: '', after: '' });
    expect(splitEdgeSpaces('')).toEqual({ before: '', core: '', after: '' });
  });

  it('is quick on a long run of spaces inside the text', () => {
    const started = performance.now();
    expect(splitEdgeSpaces(`a${' '.repeat(40_000)}b`).core).toHaveLength(40_002);
    expect(performance.now() - started).toBeLessThan(250);
  });
});

describe('what Markdown cannot say', () => {
  const empty: NodeJSON = { type: 'paragraph', attrs: { id: 'e' } };

  it('leaves out empty paragraphs between blocks', () => {
    expect(documentToMarkdown(doc(p(text('a')), empty, empty, p(text('b'))))).toBe('a\n\nb\n');
  });

  it('leaves out a hard break that ends a paragraph', () => {
    expect(documentToMarkdown(doc(p(text('a'), hardBreak)))).toBe('a\n');
  });
});

describe('importing unsupported Markdown', () => {
  const textOf = (markdown: string) => documentToMarkdown(markdownToDocument(markdown));
  const types = (markdown: string) => markdownToDocument(markdown).content.map((node) => node.type);

  it('keeps a table the document cannot hold as visible text', () => {
    const rows = Array.from({ length: 101 }, (_, row) => `| ${row} |`).join('\n');
    const tooLong = markdownToDocument(`| a |\n| --- |\n${rows}\n`);
    expect(tooLong.content.map((node) => node.type)).toEqual(['paragraph']);
    expect(JSON.stringify(tooLong)).toContain('| a | | --- | | 0 |');

    const wide = markdownToDocument(`${'| c '.repeat(13)}|\n${'| - '.repeat(13)}|\n${'| 1 '.repeat(13)}|\n`);
    expect(wide.content.map((node) => node.type)).toEqual(['paragraph']);
    expect(JSON.stringify(wide)).toContain('| c | c |');
  });

  it('keeps a table inside a quotation or a list item as the visible text of its lines', () => {
    const quoted = markdownToDocument('> | a | b |\n> |---|---|\n> | 1 | 2 |\n');
    expect(quoted.content[0]?.type).toBe('blockquote');
    expect(JSON.stringify(quoted)).toContain('| a | b | |---|---| | 1 | 2 |');
    expect(JSON.stringify(quoted)).not.toContain('"table"');

    const listed = markdownToDocument('- | a | b |\n  |---|---|\n  | 1 | 2 |\n');
    expect(listed.content[0]?.type).toBe('bulletList');
    expect(JSON.stringify(listed)).toContain('| a | b | |---|---| | 1 | 2 |');
    expect(JSON.stringify(listed)).not.toContain('"tableRow"');
  });

  it('keeps an image as its Markdown source', () => {
    const imported = markdownToDocument('Before ![a chart](https://example.com/chart.png) after');
    expect(imported.content[0]?.content).toEqual([text('Before ![a chart](https://example.com/chart.png) after')]);
  });

  it('keeps raw HTML as text and never as markup', () => {
    const imported = markdownToDocument('<script>alert(1)</script>\n\nA <b>bold</b> claim.');
    expect(types('<script>alert(1)</script>\n\nA <b>bold</b> claim.')).toEqual(['paragraph', 'paragraph']);
    expect(imported.content[0]?.content).toEqual([text('<script>alert(1)</script>')]);
    expect(imported.content[1]?.content).toEqual([text('A <b>bold</b> claim.')]);
  });

  it('keeps a link with a forbidden scheme as the text that was written', () => {
    const imported = markdownToDocument('[click](javascript:alert(1)) and [file](file:///etc/hosts) and [ok](https://example.com)');
    const marks = (imported.content[0]?.content ?? []).flatMap((node) => node.marks ?? []);
    expect(marks).toEqual([{ type: 'link', attrs: { href: 'https://example.com' } }]);
    expect(JSON.stringify(imported)).toContain('[click](javascript:alert(1))');
  });

  it('turns heading levels below three into level three', () => {
    expect(textOf('##### Deep')).toBe('### Deep\n');
  });

  it('reads the other spellings of the supported syntax', () => {
    expect(textOf('Title\n=====\n\n*em* __strong__\n\n* a\n* b\n\ntext\n\n    indented code\n\n***\n\n<https://example.com>\n')).toBe(
      '# Title\n\n_em_ **strong**\n\n- a\n- b\n\ntext\n\n```\nindented code\n```\n\n---\n\n[https://example.com](https://example.com)\n',
    );
  });

  it('joins the lines of a paragraph with spaces', () => {
    expect(textOf('one\ntwo\nthree')).toBe('one two three\n');
  });
});

describe('export options', () => {
  const article = doc(
    paragraph('a', text('We ran it. '), text('6 of 10 ', claim('c1'), comment('m1')), text('tests passed', claim('c1'), bold), text('. Fine.')),
    bullets(item(paragraph('b', text('TODO: add the old numbers'))), item(paragraph('c', text('Latency stayed low', claim('c2'))))),
    paragraph('d', text('TODO: conclusion'), { type: 'hardBreak' }, text('Kept line. TODO: not a marker here')),
    paragraph('e', text('Unlinked claim', claim('c3'), comment('m2'))),
  );

  it('numbers footnotes in document order and lists them at the end', () => {
    expect(documentToMarkdown(article, { footnotes: { c2: 'results.csv, row 4', c1: 'notes.md *Results*', unused: 'x' } })).toBe(
      [
        'We ran it. 6 of 10 **tests passed[^1]**. Fine.',
        '',
        '- TODO: add the old numbers',
        '- Latency stayed low[^2]',
        '',
        'TODO: conclusion\\',
        'Kept line. TODO: not a marker here',
        '',
        'Unlinked claim',
        '',
        '[^1]: notes.md \\*Results\\*',
        '[^2]: results.csv, row 4',
        '',
      ].join('\n'),
    );
  });

  it('writes comments as hidden lines after the block they start in', () => {
    const markdown = documentToMarkdown(article, { comments: { m1: 'Lead with\nwhat went wrong --> now', m2: 'Check this.' } });
    expect(markdown).toContain('We ran it. 6 of 10 **tests passed**. Fine.\n\n<!-- Comment: Lead with what went wrong --&gt; now -->\n\n- TODO');
    expect(markdown.endsWith('Unlinked claim\n\n<!-- Comment: Check this. -->\n')).toBe(true);
  });

  it('keeps TODO markers by default', () => {
    expect(documentToMarkdown(article)).toContain('TODO: conclusion');
  });

  it('drops TODO lines, paragraphs and list items when asked, and nothing else', () => {
    expect(documentToMarkdown(article, { includeTodos: false })).toBe(
      'We ran it. 6 of 10 **tests passed**. Fine.\n\n- Latency stayed low\n\nKept line. TODO: not a marker here\n\nUnlinked claim\n',
    );
  });

  it('drops a list or quotation left empty by removed TODOs, and keeps TODO headings and code', () => {
    const todos = doc(
      { type: 'heading', attrs: { id: 'h', level: 2 }, content: [text('TODO: a heading stays')] },
      bullets(item(paragraph('x', text('  TODO: only item')), paragraph('y', text('with detail')))),
      quote(paragraph('z', text('TODO: quoted'))),
      codeBlock(null, 'TODO: in code'),
    );
    expect(documentToMarkdown(todos, { includeTodos: false })).toBe('## TODO: a heading stays\n\n```\nTODO: in code\n```\n');
  });

  it('does not number a footnote whose claim was dropped with a TODO', () => {
    const dropped = doc(paragraph('a', text('TODO: check '), text('this', claim('c1'))), paragraph('b', text('kept', claim('c2'))));
    expect(documentToMarkdown(dropped, { includeTodos: false, footnotes: { c1: 'one', c2: 'two' } })).toBe('kept[^1]\n\n[^1]: two\n');
  });
});
