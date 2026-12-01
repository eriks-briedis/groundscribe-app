import { describe, expect, it } from 'vitest';

import { blockIds, createTestEditor, doc, paragraph, pasteText, placeCaret, rangeOf, table, text } from '../testing';
import { looksLikeMarkdown } from './markdownPaste';

const DRAFT = '# Notes on a failed eval\n\nWe moved the suite.\n\n- 6 of 10 passed\n- 4 failed\n\n```py\nprint(1)\n```\n';

describe('recognising pasted Markdown', () => {
  it.each([
    ['a document with a heading', '# Title\n\nText'],
    ['a list of several items', 'Shopping:\n- milk\n- eggs'],
    ['a numbered list', '1. one\n2. two'],
    ['a fenced code block', 'Run:\n```\nmake\n```'],
    ['a table', '| a | b |\n| --- | --- |\n| 1 | 2 |'],
    ['a table without outer pipes and with alignments', 'a | b\n:-- | --:\n1 | 2'],
  ])('takes %s as Markdown', (_name, value) => {
    expect(looksLikeMarkdown(value)).toBe(true);
  });

  it.each([
    ['a single line, even one that starts with a hash', '# just a line'],
    ['ordinary paragraphs', 'First line.\nSecond line.'],
    ['a single dash-led line among prose', 'He said:\n- no\nand left.'],
    ['a hash without a space', 'Issue\n#42 is open'],
    ['a line of dashes', 'Total\n-----'],
    ['a pipe in prose', 'Left | right\nand more'],
  ])('leaves %s as plain text', (_name, value) => {
    expect(looksLikeMarkdown(value)).toBe(false);
  });
});

describe('recognising a very long line', () => {
  // A pattern that tries each split of a run of spaces again takes seconds on this; it must not take the page's time.
  it.each([
    ['spaces', ' '.repeat(40_000)],
    ['spaces before a word', `${' '.repeat(40_000)}x`],
  ])('is answered at once, as %s', (_name, line) => {
    const started = performance.now();
    expect(looksLikeMarkdown(`${line}\nmore`)).toBe(false);
    expect(performance.now() - started).toBeLessThan(250);
  });
});

describe('pasting plain text', () => {
  const empty = () => createTestEditor(doc({ type: 'paragraph', attrs: { id: 'start' } }));

  it('turns a pasted Markdown draft into headings, lists and code', () => {
    const editor = empty();
    pasteText(editor, DRAFT);
    const types: string[] = [];
    editor.state.doc.forEach((node) => types.push(node.type.name));
    expect(types).toEqual(['heading', 'paragraph', 'bulletList', 'codeBlock']);
    expect(editor.state.doc.lastChild?.attrs.language).toBe('py');
    expect(new Set(blockIds(editor)).size).toBe(blockIds(editor).length);
  });

  it('turns a pasted pipe table into a table', () => {
    const editor = empty();
    pasteText(editor, '| Suite | Passed |\n| --- | ---: |\n| v2 | 6 of 10 |\n');
    expect(editor.state.doc.children.map((node) => node.type.name)).toEqual(['table']);
    expect(editor.state.doc.firstChild?.textContent).toBe('SuitePassedv26 of 10');
  });

  it('pastes a pipe table into a cell as the text of the cell', () => {
    const editor = createTestEditor(doc(table('t', ['A'], [['x']])));
    placeCaret(editor, rangeOf(editor, 'x').to);
    pasteText(editor, '| a | b |\n| --- | --- |\n| 1 | 2 |');
    expect(editor.state.doc.childCount).toBe(1);
    expect(editor.state.doc.firstChild?.childCount).toBe(2);
  });

  it('pastes ordinary text as text', () => {
    const editor = empty();
    pasteText(editor, 'Just a # sentence, and * another.');
    expect(editor.state.doc.textContent).toBe('Just a # sentence, and * another.');
    expect(editor.state.doc.firstChild?.type.name).toBe('paragraph');
  });

  it('keeps Markdown literal when it is pasted into a code block', () => {
    const editor = createTestEditor(doc({ type: 'codeBlock', attrs: { id: 'code', language: null }, content: [text('x')] }));
    placeCaret(editor, rangeOf(editor, 'x').to);
    pasteText(editor, DRAFT);
    expect(editor.state.doc.childCount).toBe(1);
    expect(editor.state.doc.textContent).toContain('# Notes on a failed eval');
  });

  it('is undone in one step', () => {
    const editor = createTestEditor(doc(paragraph('start', text('Before.'))));
    const before = editor.getJSON();
    placeCaret(editor, rangeOf(editor, 'Before.').to);
    pasteText(editor, DRAFT);
    editor.commands.undo();
    expect(editor.getJSON()).toEqual(before);
  });
});
