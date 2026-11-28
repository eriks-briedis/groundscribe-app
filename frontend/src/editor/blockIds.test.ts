import { describe, expect, it } from 'vitest';

import { extractAnnotations, resolveAnchor } from './anchors';
import { ensureBlockIds } from './blockIds';
import { markdownToDocument } from './markdown';
import { documentFromJSON } from './schema/schema';
import { blockIds, claim, copySelection, createTestEditor, doc, paragraph, pasteHtml, placeCaret, rangeOf, select, text, type } from './testing';
import type { DocumentJSON } from './types';

const two = () => doc(paragraph('first', text('First paragraph')), paragraph('second', text('Second paragraph')));

function unique(ids: string[]): boolean {
  return ids.every(Boolean) && new Set(ids).size === ids.length;
}

describe('block ids', () => {
  it('keeps the ids a document arrives with', () => {
    const editor = createTestEditor(two());
    expect(blockIds(editor)).toEqual(['first', 'second']);
  });

  it('gives every text block of an imported document a short unique id', () => {
    const imported = markdownToDocument('# Title\n\ntext\n\n- item\n\n> quote\n\n```\ncode\n```\n');
    const ids = JSON.stringify(imported).match(/"id":"[^"]+"/g) ?? [];
    expect(ids).toHaveLength(5);
    expect(new Set(ids).size).toBe(5);
    for (const id of ids) expect(id).toMatch(/^"id":"[a-z0-9]{10}"$/);
  });

  it('fills in missing ids and renames duplicates without touching the others', () => {
    const loose: DocumentJSON = doc(
      paragraph('kept', text('a')),
      { type: 'paragraph', content: [text('b')] },
      paragraph('kept', text('c')),
    );
    const ids: string[] = [];
    ensureBlockIds(documentFromJSON(loose)).forEach((block) => ids.push(block.attrs.id as string));
    expect(ids[0]).toBe('kept');
    expect(unique(ids)).toBe(true);
  });

  it('keeps a block id through edits to its text', () => {
    const editor = createTestEditor(two());
    placeCaret(editor, rangeOf(editor, 'First').to);
    type(editor, ' edited');
    editor.commands.toggleBold();
    expect(blockIds(editor)).toEqual(['first', 'second']);
  });

  it('gives the second half of a split paragraph a new id', () => {
    const editor = createTestEditor(two());
    placeCaret(editor, rangeOf(editor, 'First').to);
    editor.commands.splitBlock();
    const ids = blockIds(editor);
    expect(ids).toHaveLength(3);
    expect(ids[0]).toBe('first');
    expect(ids[2]).toBe('second');
    expect(unique(ids)).toBe(true);
  });

  it('leaves the id with the text when a paragraph is split at its start', () => {
    const editor = createTestEditor(two());
    placeCaret(editor, rangeOf(editor, 'Second paragraph').from);
    editor.commands.splitBlock();
    const ids = blockIds(editor);
    expect(editor.state.doc.child(1).textContent).toBe('');
    expect(editor.state.doc.child(2).textContent).toBe('Second paragraph');
    expect(ids[0]).toBe('first');
    expect(ids[2]).toBe('second');
    expect(unique(ids)).toBe(true);
  });

  it('keeps annotations and anchors on their text when Enter is pressed before it', () => {
    const editor = createTestEditor(doc(paragraph('first', text('Intro')), paragraph('second', text('6 of 10 passed', claim('c1')))));
    const before = extractAnnotations(editor.state.doc);
    placeCaret(editor, rangeOf(editor, '6 of 10').from);
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    expect(editor.state.doc.childCount).toBe(3);
    expect(extractAnnotations(editor.state.doc)).toEqual(before);
    expect(resolveAnchor(editor.state.doc, { blockId: 'second', start: 0, end: 7, quote: '6 of 10' })).toMatchObject({ status: 'resolved' });
  });

  it('assigns an id to a block created by typing into a new line', () => {
    const editor = createTestEditor(two());
    placeCaret(editor, rangeOf(editor, 'Second paragraph').to);
    editor.commands.splitBlock();
    type(editor, 'Third');
    expect(unique(blockIds(editor))).toBe(true);
    expect(blockIds(editor)).toHaveLength(3);
  });

  it('renames the pasted copy of a block, not the original, wherever it is pasted', () => {
    const editor = createTestEditor(two());
    editor.commands.selectAll();
    const html = copySelection(editor);
    expect(html).toContain('data-block-id="second"');

    placeCaret(editor, 1);
    pasteHtml(editor, html);
    const ids = blockIds(editor);
    expect(unique(ids)).toBe(true);
    // The originals were pushed down by the paste and still carry their ids.
    expect(ids.slice(-1)).toEqual(['second']);
    expect(ids.filter((id) => id === 'first')).toHaveLength(1);
  });

  it('restores the original ids when a split is undone', () => {
    const editor = createTestEditor(two());
    select(editor, 'paragraph');
    editor.commands.splitBlock();
    editor.commands.undo();
    expect(blockIds(editor)).toEqual(['first', 'second']);
    expect(editor.state.doc.textContent).toBe('First paragraphSecond paragraph');
  });
});
