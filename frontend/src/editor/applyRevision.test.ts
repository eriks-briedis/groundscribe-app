import { describe, expect, it } from 'vitest';

import { applyRevision } from './commands';
import { documentToMarkdown, markdownToDocument } from './markdown';
import { annotatedText, blockIds, claim, comment, createTestEditor, doc, paragraph, table, text } from './testing';
import type { DocumentJSON, NodeJSON } from './types';

const plain = (id: string, value: string) => paragraph(id, text(value));
const item = (...content: NodeJSON[]): NodeJSON => ({ type: 'listItem', content });
const bullets = (...items: NodeJSON[]): NodeJSON => ({ type: 'bulletList', content: items });
const code = (id: string, value: string): NodeJSON => ({ type: 'codeBlock', attrs: { id, language: null }, content: [text(value)] });

const article = () =>
  doc(
    plain('a', 'Overlap helps.'),
    paragraph('b', text('Six of ten tests passed.', claim('c1')), text(' A decent start.', comment('m1'))),
    plain('c', 'The old index passed eight of ten.'),
  );

/** The text of each block, nested ones included, as a flat list. */
function texts(document: DocumentJSON): string[] {
  const found: string[] = [];
  const visit = (node: NodeJSON) => {
    if (node.type === 'paragraph' || node.type === 'heading' || node.type === 'codeBlock') found.push((node.content ?? []).map((child) => child.text ?? '\n').join(''));
    else (node.content ?? []).forEach(visit);
  };
  visit(document);
  return found;
}

const current = (editor: ReturnType<typeof createTestEditor>) => editor.getJSON() as DocumentJSON;

describe('applyRevision', () => {
  it('rewrites the paragraph that changed and keeps the others as they are, with their marks and ids', () => {
    const editor = createTestEditor(article());
    const revised = doc(plain('x', 'Overlap helps.'), plain('y', 'Six of ten tests passed. A decent start.'), plain('z', 'The old index passed eight of ten, which is not a difference.'));
    const result = applyRevision(editor, revised);
    expect(result).toMatchObject({ unchanged: 2, rewritten: 1, kept: 2 });
    expect(blockIds(editor).slice(0, 2)).toEqual(['a', 'b']);
    expect(annotatedText(editor)).toEqual(['Overlap helps.', 'Six of ten tests passed.{c1}', ' A decent start.{m1}', 'The old index passed eight of ten, which is not a difference.']);
  });

  it('gives the result the text of the revision, block for block', () => {
    const editor = createTestEditor(article());
    const revised = markdownToDocument('Overlap helps.\n\nA new second paragraph.\n\nThe old index passed eight of ten.\n\nAnd a closing one.\n');
    applyRevision(editor, revised);
    expect(texts(current(editor))).toEqual(texts(revised));
    expect(documentToMarkdown(current(editor))).toBe(documentToMarkdown(revised));
  });

  it('keeps the ids and marks of blocks that read the same', () => {
    const editor = createTestEditor(article());
    const revised = doc(plain('x', 'Overlap helps.'), plain('y', 'Six of ten tests passed. A decent start.'), plain('z', 'Changed ending.'));
    applyRevision(editor, revised);
    expect(blockIds(editor).slice(0, 2)).toEqual(['a', 'b']);
    expect(blockIds(editor)[2]).not.toBe('c');
    expect(annotatedText(editor)).toEqual(['Overlap helps.', 'Six of ten tests passed.{c1}', ' A decent start.{m1}', 'Changed ending.']);
  });

  it('drops the comments whose text was rewritten', () => {
    const editor = createTestEditor(article());
    applyRevision(editor, doc(plain('x', 'Overlap helps.'), plain('y', 'Six of ten tests passed, no more.'), plain('z', 'The old index passed eight of ten.')));
    expect(annotatedText(editor).join('')).not.toContain('{c1}');
    expect(annotatedText(editor).join('')).not.toContain('{m1}');
    expect(blockIds(editor)).toEqual(['a', expect.not.stringMatching(/^b$/), 'c']);
  });

  it('is one undo step that restores the document exactly, marks included', () => {
    const editor = createTestEditor(article());
    const before = current(editor);
    applyRevision(editor, markdownToDocument('Overlap helps.\n\nA different second paragraph.\n\nThe old index passed eight of ten.\n\nA new last one.\n'));
    expect(current(editor)).not.toEqual(before);
    editor.commands.undo();
    expect(current(editor)).toEqual(before);
    expect(editor.can().undo()).toBe(false);
  });

  it('is not joined to the typing before it', () => {
    const editor = createTestEditor(article());
    editor.commands.insertContentAt(2, 'xx');
    const typed = current(editor);
    applyRevision(editor, doc(plain('x', 'Something else entirely.')));
    editor.commands.undo();
    expect(current(editor)).toEqual(typed);
  });

  it('keeps every block of a pure reorder, with its marks, and one undo restores the order', () => {
    const editor = createTestEditor(article());
    const before = current(editor);
    const result = applyRevision(editor, doc(plain('x', 'The old index passed eight of ten.'), plain('y', 'Six of ten tests passed. A decent start.'), plain('z', 'Overlap helps.')));
    expect(result).toMatchObject({ kept: 3, rewritten: 0, added: 0, removed: 0 });
    expect(blockIds(editor)).toEqual(['c', 'b', 'a']);
    expect(annotatedText(editor)).toEqual(['The old index passed eight of ten.', 'Six of ten tests passed.{c1}', ' A decent start.{m1}', 'Overlap helps.']);
    editor.commands.undo();
    expect(current(editor)).toEqual(before);
  });

  it('keeps identical paragraphs one to one and never duplicates or drops a node', () => {
    const editor = createTestEditor(doc(bullets(item(plain('i1', 'Same.')), item(paragraph('i2', text('Same.', comment('m2')))), item(plain('i3', 'Other.')))));
    const result = applyRevision(editor, doc(bullets(item(plain('x', 'Other.')), item(plain('y', 'Same.')), item(plain('z', 'Same.')))));
    expect(result).toMatchObject({ kept: 3, added: 0, removed: 0 });
    const ids = blockIds(editor);
    expect(new Set(ids).size).toBe(3);
    expect([...ids].sort()).toEqual(['i1', 'i2', 'i3']);
    expect(texts(current(editor))).toEqual(['Other.', 'Same.', 'Same.']);
    expect(annotatedText(editor).filter((run) => run.includes('{m2}'))).toHaveLength(1);
  });

  it('moves a whole list with its items and marks', () => {
    const lists = doc(bullets(item(paragraph('a', text('One.', claim('c1')))), item(plain('b', 'Two.'))), plain('p', 'Between.'), bullets(item(plain('c', 'Three.'))));
    const editor = createTestEditor(lists);
    const before = current(editor);
    const result = applyRevision(editor, doc(bullets(item(plain('x', 'Three.'))), plain('y', 'Between.'), bullets(item(plain('z', 'One.')), item(plain('w', 'Two.')))));
    expect(result).toMatchObject({ kept: 4, rewritten: 0, added: 0, removed: 0 });
    expect(blockIds(editor)).toEqual(['c', 'p', 'a', 'b']);
    expect(annotatedText(editor)).toContain('One.{c1}');
    editor.commands.undo();
    expect(current(editor)).toEqual(before);
  });

  it('keeps blocks inside nested lists and code blocks that read the same, and takes structure from the revision', () => {
    const editor = createTestEditor(
      doc(plain('a', 'Intro.'), bullets(item(plain('b', 'Outer.'), bullets(item(paragraph('c', text('Inner.', comment('m1'))))))), code('k', 'x = 1')),
    );
    const before = current(editor);
    const result = applyRevision(editor, doc(plain('a', 'A new intro.'), bullets(item(plain('b', 'Outer.'), bullets(item(plain('c', 'Inner.')), item(plain('d', 'Added.'))))), code('k', 'x = 1')));
    expect(result).toMatchObject({ unchanged: 3, rewritten: 1, added: 1 });
    expect(blockIds(editor).slice(1, 3)).toEqual(['b', 'c']);
    expect(blockIds(editor)[4]).toBe('k');
    expect(annotatedText(editor)).toContain('Inner.{m1}');
    expect(texts(current(editor))).toEqual(['A new intro.', 'Outer.', 'Inner.', 'Added.', 'x = 1']);
    editor.commands.undo();
    expect(current(editor)).toEqual(before);
  });

  it('can replace everything, and an article with no text', () => {
    const editor = createTestEditor(doc(paragraph('e')));
    expect(applyRevision(editor, doc(plain('x', 'Now there is text.')))).toMatchObject({ kept: 0, added: 1 });
    expect(texts(current(editor))).toEqual(['Now there is text.']);
    editor.commands.undo();
    expect(texts(current(editor))).toEqual(['']);
  });

  it('refuses a document that does not fit the schema, and leaves the article alone', () => {
    const editor = createTestEditor(article());
    const before = current(editor);
    expect(() => applyRevision(editor, { type: 'doc', content: [{ type: 'nothing' }] })).toThrow();
    expect(current(editor)).toEqual(before);
  });
});

describe('applyRevision with a table', () => {
  const origin = { sourceId: 's1', sourceRevision: 1, table: 0, columns: ['Suite', 'Passed'], rows: [2] };
  const withTable = () => doc(plain('a', 'Overlap helps.'), table('t', ['Suite', 'Passed'], [['v2', '6 of 10']], { origin, align: [null, 'right'] }), plain('c', 'Done.'));

  it('keeps the table the article has, with its link, its ids and its alignments, when the revision reads the same', () => {
    const editor = createTestEditor(withTable());
    const revised = markdownToDocument('Overlap helps a lot.\n\n| Suite | Passed |\n| --- | ---: |\n| v2 | 6 of 10 |\n\nDone.\n');
    applyRevision(editor, revised);
    const kept = current(editor).content.find((node) => node.type === 'table');
    expect(kept).toEqual(withTable().content[1]);
    expect(blockIds(editor)).toContain('tr1c1');
  });

  it('keeps the comments on its cells', () => {
    const base = withTable();
    const row: NodeJSON = {
      type: 'tableRow',
      content: [
        { type: 'tableCell', attrs: { id: 'x0' }, content: [text('v2')] },
        { type: 'tableCell', attrs: { id: 'x1' }, content: [text('6 of 10', comment('m1'))] },
      ],
    };
    const [intro, results, outro] = base.content;
    const commented = doc(intro as NodeJSON, { ...(results as NodeJSON), content: [...((results as NodeJSON).content ?? []).slice(0, 1), row] }, outro as NodeJSON);
    const editor = createTestEditor(commented);
    applyRevision(editor, markdownToDocument('Overlap helps a lot.\n\n| Suite | Passed |\n| --- | --- |\n| v2 | 6 of 10 |\n\nDone.\n'));
    expect(annotatedText(editor)).toContain('6 of 10{m1}');
  });
});
