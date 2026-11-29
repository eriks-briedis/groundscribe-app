import { describe, expect, it, vi } from 'vitest';

import { anchorFromRange, extractAnnotations, type Anchor } from './anchors';
import { addComment, appendDocument, applyClaims, getSelection, removeAnnotation, replaceAnchor, scrollToAnnotation, setDocument } from './commands';
import { documentToMarkdown } from './markdown';
import { presentAnnotations } from './plugins/annotationView';
import {
  annotatedText,
  blockIds,
  claim,
  comment,
  createTestEditor,
  doc,
  paragraph,
  placeCaret,
  rangeOf,
  select,
  text,
  type,
} from './testing';
import type { DocumentJSON } from './types';

const article = () =>
  doc(
    paragraph('intro', text('We moved the suite. '), text('6 of 10 tests passed', claim('c1')), text('. A decent first result.', comment('m1'))),
    paragraph('next', text('The old index passed 8 of 10.')),
  );

const anchorOf = (editor: ReturnType<typeof createTestEditor>, needle: string): Anchor => {
  const { from, to } = rangeOf(editor, needle);
  const anchor = anchorFromRange(editor.state.doc, from, to);
  if (!anchor) throw new Error('no anchor');
  return anchor;
};

const markdown = (editor: ReturnType<typeof createTestEditor>) => documentToMarkdown(editor.getJSON() as DocumentJSON);

describe('getSelection', () => {
  it('reports the anchor and text of the selection', () => {
    const editor = createTestEditor(article());
    select(editor, 'old index');
    expect(getSelection(editor)).toEqual({
      anchor: { blockId: 'next', start: 4, end: 13, quote: 'old index' },
      text: 'old index',
      empty: false,
    });
  });

  it('reports a caret as empty', () => {
    const editor = createTestEditor(article());
    placeCaret(editor, 3);
    expect(getSelection(editor)).toMatchObject({ text: '', empty: true, anchor: { blockId: 'intro', start: 2, end: 2 } });
  });
});

describe('addComment and removeAnnotation', () => {
  it('marks the selection as a comment', () => {
    const editor = createTestEditor(article());
    select(editor, 'old index');
    expect(addComment(editor, 'm2')).toBe(true);
    expect(annotatedText(editor)).toContain('old index{m2}');
  });

  it('does nothing without a selection', () => {
    const editor = createTestEditor(article());
    placeCaret(editor, 3);
    expect(addComment(editor, 'm2')).toBe(false);
  });

  it('removes an annotation from all of its text and leaves the others', () => {
    const editor = createTestEditor(article());
    expect(removeAnnotation(editor, 'comment', 'm1')).toBe(true);
    expect(annotatedText(editor)).toEqual(['We moved the suite. ', '6 of 10 tests passed{c1}', '. A decent first result.', 'The old index passed 8 of 10.']);
    expect(removeAnnotation(editor, 'comment', 'm1')).toBe(false);
  });

  it('can be undone', () => {
    const editor = createTestEditor(article());
    removeAnnotation(editor, 'claim', 'c1');
    editor.commands.undo();
    expect(annotatedText(editor)).toContain('6 of 10 tests passed{c1}');
  });
});

describe('applyClaims', () => {
  it('marks the claims whose anchors resolve and reports the rest as stale', () => {
    const editor = createTestEditor(article());
    const result = applyClaims(editor, [
      { claimId: 'c2', anchor: anchorOf(editor, 'The old index passed 8 of 10') },
      { claimId: 'c3', anchor: { blockId: 'intro', start: 20, end: 40, quote: '9 of 10 tests passed' } },
      { claimId: 'c4', anchor: { blockId: 'gone', start: 0, end: 1, quote: 'x' } },
    ]);
    expect(result).toEqual({ applied: ['c2'], stale: ['c3', 'c4'] });
    expect(annotatedText(editor)).toContain('The old index passed 8 of 10{c2}');
    expect(annotatedText(editor).join('')).not.toContain('c3');
  });

  it('does not let a result for older text land on text edited since', () => {
    const editor = createTestEditor(article());
    const checked = anchorOf(editor, 'The old index passed 8 of 10');
    select(editor, '8 of 10');
    type(editor, '9 of 10');
    expect(applyClaims(editor, [{ claimId: 'c2', anchor: checked }])).toEqual({ applied: [], stale: ['c2'] });
    expect(annotatedText(editor)).toContain('The old index passed 9 of 10.');
  });

  it('follows text that moved inside its block', () => {
    const editor = createTestEditor(article());
    const checked = anchorOf(editor, 'old index');
    placeCaret(editor, rangeOf(editor, 'The old').from);
    type(editor, 'For comparison: ');
    expect(applyClaims(editor, [{ claimId: 'c2', anchor: checked }]).applied).toEqual(['c2']);
    expect(annotatedText(editor)).toContain('old index{c2}');
  });

  it('moves a claim that is placed again', () => {
    const editor = createTestEditor(article());
    applyClaims(editor, [{ claimId: 'c1', anchor: anchorOf(editor, 'old index') }]);
    expect(annotatedText(editor).filter((run) => run.includes('{c1}'))).toEqual(['old index{c1}']);
  });

  it('changes nothing when the claim is already in place', () => {
    const editor = createTestEditor(article());
    const onUpdate = vi.fn();
    editor.on('update', onUpdate);
    expect(applyClaims(editor, [{ claimId: 'c1', anchor: anchorOf(editor, '6 of 10 tests passed') }]).applied).toEqual(['c1']);
    expect(onUpdate).not.toHaveBeenCalled();
  });

  it('is not a step in the undo history', () => {
    const editor = createTestEditor(article());
    placeCaret(editor, rangeOf(editor, 'We moved').from);
    type(editor, 'Typed. ');
    applyClaims(editor, [{ claimId: 'c2', anchor: anchorOf(editor, 'old index') }]);
    editor.commands.undo();
    expect(editor.state.doc.textContent.startsWith('We moved')).toBe(true);
    expect(annotatedText(editor)).toContain('old index{c2}');
  });
});

describe('replaceAnchor', () => {
  it('replaces the anchored text with content read from Markdown', () => {
    const editor = createTestEditor(article());
    expect(replaceAnchor(editor, anchorOf(editor, 'A decent first result'), 'A **disappointing** result')).toEqual({ status: 'replaced' });
    expect(markdown(editor)).toContain('6 of 10 tests passed. A **disappointing** result.');
  });

  it('keeps annotations on the text it did not touch', () => {
    const editor = createTestEditor(article());
    replaceAnchor(editor, anchorOf(editor, 'We moved the suite'), 'The suite moved');
    expect(annotatedText(editor)).toEqual(['The suite moved. ', '6 of 10 tests passed{c1}', '. A decent first result.{m1}', 'The old index passed 8 of 10.']);
  });

  it('removes a claim whose text it replaces and keeps a comment that covered the range', () => {
    const editor = createTestEditor(
      doc(paragraph('p', text('Intro. ', comment('m1')), text('6 of 10 passed', comment('m1'), claim('c1')), text(' today.', comment('m1')))),
    );
    replaceAnchor(editor, anchorOf(editor, '6 of 10 passed'), 'Most failed');
    expect(annotatedText(editor)).toEqual(['Intro. Most failed today.{m1}']);
  });

  it('refuses a stale anchor and leaves the document alone', () => {
    const editor = createTestEditor(article());
    const proposed = anchorOf(editor, 'A decent first result');
    select(editor, 'decent');
    type(editor, 'poor');
    const before = editor.getJSON();
    expect(replaceAnchor(editor, proposed, 'Something else')).toEqual({ status: 'stale', reason: 'text-changed' });
    expect(editor.getJSON()).toEqual(before);
  });

  it('refuses an anchor whose block is gone', () => {
    const editor = createTestEditor(article());
    expect(replaceAnchor(editor, { blockId: 'gone', start: 0, end: 1, quote: 'x' }, 'y')).toEqual({ status: 'stale', reason: 'block-missing' });
  });

  it('is undone in one step', () => {
    const editor = createTestEditor(article());
    const before = editor.getJSON();
    replaceAnchor(editor, anchorOf(editor, 'The old index passed 8 of 10.'), 'First.\n\nSecond.\n\n- a list');
    expect(editor.state.doc.childCount).toBe(4);
    editor.commands.undo();
    expect(editor.getJSON()).toEqual(before);
  });

  it('keeps the block id when a whole paragraph becomes several blocks, and gives the new ones their own', () => {
    const editor = createTestEditor(article());
    replaceAnchor(editor, anchorOf(editor, 'The old index passed 8 of 10.'), 'First.\n\nSecond.');
    const ids = blockIds(editor);
    expect(ids.slice(0, 2)).toEqual(['intro', 'next']);
    expect(new Set(ids).size).toBe(3);
    expect(editor.state.doc.child(1).textContent).toBe('First.');
  });

  it('deletes the range for empty Markdown', () => {
    const editor = createTestEditor(article());
    replaceAnchor(editor, anchorOf(editor, ' A decent first result.'), '');
    expect(editor.state.doc.firstChild?.textContent).toBe('We moved the suite. 6 of 10 tests passed.');
  });

  it('inserts the text as it is inside a code block', () => {
    const editor = createTestEditor(doc({ type: 'codeBlock', attrs: { id: 'code', language: null }, content: [text('let a = 1;')] }));
    replaceAnchor(editor, { blockId: 'code', start: 4, end: 5, quote: 'a' }, '**b**');
    expect(editor.state.doc.textContent).toBe('let **b** = 1;');
  });
});

describe('appendDocument', () => {
  const appended = doc(paragraph('draft-1', text('First of the draft.')), paragraph('draft-2', text('Second of the draft.')));

  it('adds the blocks after the last one and leaves the author\'s own text alone', () => {
    const editor = createTestEditor(article());
    const before = editor.getJSON().content ?? [];
    appendDocument(editor, appended);
    expect(editor.getJSON().content).toEqual([...before, ...(appended.content ?? [])]);
  });

  it('is one undo step', () => {
    const editor = createTestEditor(article());
    const before = editor.getJSON();
    appendDocument(editor, appended);
    editor.commands.undo();
    expect(editor.getJSON()).toEqual(before);
  });

  it('gives a block that clashes with an existing id an id of its own', () => {
    const editor = createTestEditor(article());
    appendDocument(editor, doc(paragraph('intro', text('Another opening.'))));
    const ids = blockIds(editor);
    expect(ids).toHaveLength(3);
    expect(new Set(ids).size).toBe(3);
    expect(ids[0]).toBe('intro');
  });
});

describe('setDocument', () => {
  const replacement = doc(paragraph('new', text('A new document.')));

  it('replaces the content and forgets the history by default', () => {
    const editor = createTestEditor(article());
    const onUpdate = vi.fn();
    editor.on('update', onUpdate);
    type(editor, 'x');
    onUpdate.mockClear();
    setDocument(editor, replacement);
    expect(editor.getJSON()).toEqual(replacement);
    expect(editor.can().undo()).toBe(false);
    expect(onUpdate).not.toHaveBeenCalled();
  });

  it('replaces the content as one undoable step when asked', () => {
    const editor = createTestEditor(article());
    const before = editor.getJSON();
    setDocument(editor, replacement, { history: 'undoable' });
    expect(editor.getJSON()).toEqual(replacement);
    editor.commands.undo();
    expect(editor.getJSON()).toEqual(before);
  });

  it('gives blocks without ids their ids', () => {
    const editor = createTestEditor(article());
    setDocument(editor, doc({ type: 'paragraph', content: [text('No id yet.')] }));
    expect(blockIds(editor)[0]).toMatch(/^[a-z0-9]{10}$/);
  });

  it('draws the new document with the annotation states the editor has now, not the ones it started with', () => {
    const editor = createTestEditor(article());
    editor.view.dispatch(
      presentAnnotations(editor.state, {
        claimStates: { c9: 'contradicted' },
        selectedClaimId: 'c9',
        selectedCommentId: null,
        comments: [{ id: 'm9', number: 3, status: 'proposed' }],
      }),
    );
    setDocument(editor, doc(paragraph('new', text('A new claim', claim('c9')), text(' and a comment', comment('m9')))));
    const drawn = editor.view.dom;
    expect(drawn.querySelector('.claim')).toHaveClass('claim--contradicted', 'claim--selected');
    expect(drawn.querySelector('.comment-badge')).toHaveTextContent('3');
    expect(drawn.querySelector('.comment-mark')).toHaveClass('comment-mark--proposed');
  });

  it('drops a link whose address is not allowed and keeps its text', () => {
    const editor = createTestEditor(article());
    const link = (href: string) => ({ type: 'link', attrs: { href } });
    setDocument(editor, doc(paragraph('new', text('bad', link('javascript:alert(1)')), text(' good', link('https://example.com')))));
    expect(editor.getJSON()).toEqual(doc(paragraph('new', text('bad'), text(' good', link('https://example.com')))));
  });

  it('refuses a document that does not fit the schema', () => {
    const editor = createTestEditor(article());
    expect(() => setDocument(editor, doc({ type: 'table' }))).toThrow();
    expect(editor.state.doc.childCount).toBe(2);
  });
});

describe('scrollToAnnotation', () => {
  it('scrolls the annotation into view and says whether it exists', () => {
    const editor = createTestEditor(article());
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
    expect(scrollToAnnotation(editor, 'claim', 'c1')).toBe(true);
    expect(scrolled.mock.contexts[0]).toHaveProperty('textContent', '6 of 10 tests passed');
    expect(scrollToAnnotation(editor, 'claim', 'missing')).toBe(false);
  });
});

describe('annotations after commands', () => {
  it('are extracted from the live document with their new places', () => {
    const editor = createTestEditor(article());
    replaceAnchor(editor, anchorOf(editor, 'We moved the suite. '), '');
    expect(extractAnnotations(editor.state.doc)[0]).toEqual({ id: 'c1', kind: 'claim', blockId: 'intro', start: 0, end: 20, text: '6 of 10 tests passed' });
  });
});
