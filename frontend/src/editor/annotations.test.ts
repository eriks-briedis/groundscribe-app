import { describe, expect, it } from 'vitest';

import {
  annotatedText,
  bold,
  claim,
  comment,
  copySelection,
  createTestEditor,
  doc,
  paragraph,
  pasteHtml,
  placeCaret,
  rangeOf,
  select,
  text,
  type,
} from './testing';

const article = () =>
  doc(
    paragraph('intro', text('Before. '), text('6 of 10 tests passed', claim('c1'), comment('m1')), text('. After.')),
    paragraph('end', text('The end.')),
  );

describe('annotation marks', () => {
  it('survive formatting applied to part of their text', () => {
    const editor = createTestEditor(article());
    select(editor, '10 tests');
    editor.commands.toggleBold();
    editor.commands.toggleCode();
    expect(annotatedText(editor)).toEqual(['Before. ', '6 of {c1,m1}', '10 tests{c1,m1}', ' passed{c1,m1}', '. After.', 'The end.']);
  });

  it('are not extended by typing at their end', () => {
    const editor = createTestEditor(article());
    placeCaret(editor, rangeOf(editor, '6 of 10 tests passed').to);
    type(editor, ' today');
    expect(annotatedText(editor)).toEqual(['Before. ', '6 of 10 tests passed{c1,m1}', ' today. After.', 'The end.']);
  });

  it('are not extended by typing at their start', () => {
    const editor = createTestEditor(article());
    placeCaret(editor, rangeOf(editor, '6 of 10 tests passed').from);
    type(editor, 'Only ');
    expect(annotatedText(editor)).toEqual(['Before. Only ', '6 of 10 tests passed{c1,m1}', '. After.', 'The end.']);
  });

  it('grow with text typed inside them', () => {
    const editor = createTestEditor(article());
    placeCaret(editor, rangeOf(editor, '6 of 10').to);
    type(editor, ' unit');
    expect(annotatedText(editor)).toContain('6 of 10 unit tests passed{c1,m1}');
  });

  it('allow several comments on the same text', () => {
    const editor = createTestEditor(article());
    select(editor, 'tests passed. After');
    editor.view.dispatch(editor.state.tr.addMark(editor.state.selection.from, editor.state.selection.to, editor.schema.mark('comment', { commentId: 'm2' })));
    expect(annotatedText(editor)).toEqual(['Before. ', '6 of 10 {c1,m1}', 'tests passed{c1,m1,m2}', '. After{m2}', '.', 'The end.']);
  });

  it('let a new claim replace the claim it overlaps instead of stacking', () => {
    const editor = createTestEditor(article());
    select(editor, 'tests passed. After');
    editor.view.dispatch(editor.state.tr.addMark(editor.state.selection.from, editor.state.selection.to, editor.schema.mark('claim', { claimId: 'c2' })));
    expect(annotatedText(editor)).toEqual(['Before. ', '6 of 10 {c1,m1}', 'tests passed{c2,m1}', '. After{c2}', '.', 'The end.']);
  });

  it('are written to the clipboard with their ids and no state', () => {
    const editor = createTestEditor(article());
    select(editor, '6 of 10 tests passed');
    const html = copySelection(editor);
    expect(html).toContain('data-claim-id="c1"');
    expect(html).toContain('data-comment-id="m1"');
    expect(html).not.toContain('claim--');
  });
});

describe('pasting annotated text', () => {
  it('drops the marks from a copy while the original is still in the document', () => {
    const editor = createTestEditor(article());
    select(editor, '6 of 10 tests passed');
    const html = copySelection(editor);
    placeCaret(editor, rangeOf(editor, 'The end.').to);
    pasteHtml(editor, html);
    expect(annotatedText(editor)).toEqual(['Before. ', '6 of 10 tests passed{c1,m1}', '. After.', 'The end.6 of 10 tests passed']);
  });

  it('keeps the marks when the text was cut, so a move carries its annotations', () => {
    const editor = createTestEditor(article());
    select(editor, '6 of 10 tests passed');
    const html = copySelection(editor);
    editor.commands.deleteSelection();
    placeCaret(editor, rangeOf(editor, 'The end.').to);
    pasteHtml(editor, html);
    expect(annotatedText(editor)).toEqual(['Before. . After.', 'The end.', '6 of 10 tests passed{c1,m1}']);
  });

  it('keeps the formatting of a copy while dropping its annotations', () => {
    const editor = createTestEditor(doc(paragraph('p', text('claimed', bold, claim('c1'))), paragraph('q', text('x'))));
    select(editor, 'claimed');
    const html = copySelection(editor);
    placeCaret(editor, rangeOf(editor, 'x').to);
    pasteHtml(editor, html);
    const pasted = editor.state.doc.lastChild?.lastChild;
    expect(pasted?.text).toBe('claimed');
    expect(pasted?.marks.map((mark) => mark.type.name)).toEqual(['bold']);
  });

  it('keeps the marks when a copy is pasted over the original itself', () => {
    const editor = createTestEditor(article());
    select(editor, '6 of 10 tests passed');
    pasteHtml(editor, copySelection(editor));
    expect(annotatedText(editor)).toEqual(['Before. ', '6 of 10 tests passed{c1,m1}', '. After.', 'The end.']);
  });

  it('strips only the annotation that still exists when part of the text was cut', () => {
    const editor = createTestEditor(
      doc(paragraph('p', text('claimed', claim('c1')), text(' and '), text('commented', comment('m1'))), paragraph('q', text('x'))),
    );
    editor.commands.selectAll();
    const html = copySelection(editor);
    editor.view.dispatch(editor.state.tr.delete(rangeOf(editor, 'claimed').from, rangeOf(editor, 'claimed').to));
    placeCaret(editor, rangeOf(editor, 'x').to);
    pasteHtml(editor, html);
    expect(annotatedText(editor).filter((run) => run.includes('{'))).toEqual(['commented{m1}', 'claimed{c1}']);
  });
});
