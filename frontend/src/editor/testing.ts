/** Test support: a live editor without React, and small builders for documents. */
import { Editor } from '@tiptap/core';
import { TextSelection } from '@tiptap/pm/state';
import { afterEach } from 'vitest';

import { editorExtensions, type EditorBehaviour } from './extensions';
import type { DocumentJSON, MarkJSON, NodeJSON } from './types';

const noop = () => undefined;

const QUIET_BEHAVIOUR: EditorBehaviour = {
  initial: { claimStates: {}, selectedClaimId: null, selectedCommentId: null, comments: [] },
  onClaimClick: noop,
  onCommentClick: noop,
  onRequestLink: noop,
  onRequestComment: noop,
  onProposalChoice: noop,
  onProposalsUnplaced: noop,
  initialTables: { sources: null, links: {} },
  sourceHref: () => '',
  onTableSource: noop,
  onTableUpdate: noop,
};

/** jsdom has no layout; the editor only needs these calls not to fail. */
export function stubLayout(): void {
  const noRects = () => [] as unknown as DOMRectList;
  const noRect = () => new DOMRect();
  Range.prototype.getClientRects = noRects;
  Range.prototype.getBoundingClientRect = noRect;
  Element.prototype.getClientRects = noRects;
  Element.prototype.scrollIntoView = noop;
  document.elementFromPoint = () => null;
  Selection.prototype.modify = noop;
}

const created: Editor[] = [];

// A live view keeps timers; one left behind would fire after the test environment is gone.
afterEach(() => {
  for (const editor of created.splice(0)) editor.destroy();
});

export function createTestEditor(content: DocumentJSON, behaviour: Partial<EditorBehaviour> = {}): Editor {
  stubLayout();
  const editor = new Editor({
    element: document.createElement('div'),
    extensions: editorExtensions({ ...QUIET_BEHAVIOUR, ...behaviour }),
    content,
  });
  created.push(editor);
  return editor;
}

export const text = (value: string, ...marks: MarkJSON[]): NodeJSON =>
  marks.length > 0 ? { type: 'text', text: value, marks } : { type: 'text', text: value };
export const bold: MarkJSON = { type: 'bold' };
export const claim = (claimId: string): MarkJSON => ({ type: 'claim', attrs: { claimId } });
export const comment = (commentId: string): MarkJSON => ({ type: 'comment', attrs: { commentId } });
export const paragraph = (id: string, ...content: NodeJSON[]): NodeJSON => ({ type: 'paragraph', attrs: { id }, content });
export const doc = (...content: NodeJSON[]): DocumentJSON => ({ type: 'doc', content });

/**
 * A table of text cells. The ids are `<id>h<column>` for the header cells and `<id>r<row>c<column>` for the others,
 * rows counted from 1.
 */
export function table(id: string, header: readonly string[], rows: readonly (readonly string[])[] = [], attrs: Record<string, unknown> = {}): NodeJSON {
  const cell = (type: string, cellId: string, value: string): NodeJSON => ({ type, attrs: { id: cellId }, ...(value === '' ? {} : { content: [text(value)] }) });
  return {
    type: 'table',
    attrs: { id, align: header.map(() => null), origin: null, ...attrs },
    content: [
      { type: 'tableRow', content: header.map((value, column) => cell('tableHeader', `${id}h${column}`, value)) },
      ...rows.map((row, index) => ({ type: 'tableRow', content: row.map((value, column) => cell('tableCell', `${id}r${index + 1}c${column}`, value)) })),
    ],
  };
}

/** The position of `needle` in the document's text, as a ProseMirror range. */
export function rangeOf(editor: Editor, needle: string): { from: number; to: number } {
  let found: { from: number; to: number } | null = null;
  editor.state.doc.descendants((node, pos) => {
    if (found || !node.isTextblock) return !found;
    const at = node.textContent.indexOf(needle);
    if (at >= 0) found = { from: pos + 1 + at, to: pos + 1 + at + needle.length };
    return false;
  });
  if (!found) throw new Error(`"${needle}" is not in the document`);
  return found;
}

export function select(editor: Editor, needle: string): void {
  const { from, to } = rangeOf(editor, needle);
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, from, to)));
}

export function placeCaret(editor: Editor, pos: number): void {
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, pos)));
}

/** Types the way the keyboard does: over the selection, with the marks the caret has, after what the editor makes of text input. */
export function type(editor: Editor, value: string): void {
  const { view } = editor;
  const { from, to } = view.state.selection;
  const insert = () => view.state.tr.insertText(value, from, to);
  if (!view.someProp('handleTextInput', (handle) => handle(view, from, to, value, insert))) view.dispatch(insert());
}

/** Presses a key in the editor; whether the editor took it, which is what keeps the browser from also acting on it. */
export function press(editor: Editor, key: string, { shift = false, mod = false }: { shift?: boolean; mod?: boolean } = {}): boolean {
  const event = new KeyboardEvent('keydown', { key, shiftKey: shift, ctrlKey: mod, bubbles: true, cancelable: true });
  editor.view.dom.dispatchEvent(event);
  return event.defaultPrevented;
}

/** The annotation ids on each run of text, for assertions that read like the document. */
export function annotatedText(editor: Editor): string[] {
  const runs: string[] = [];
  editor.state.doc.descendants((node) => {
    if (!node.isText) return true;
    const ids = node.marks
      .filter((mark) => mark.type.name === 'claim' || mark.type.name === 'comment')
      .map((mark) => (mark.attrs.claimId ?? mark.attrs.commentId) as string);
    runs.push(ids.length > 0 ? `${node.text}{${ids.join(',')}}` : (node.text ?? ''));
    return false;
  });
  return runs;
}

export function blockIds(editor: Editor): string[] {
  const ids: string[] = [];
  editor.state.doc.descendants((node) => {
    if (node.isTextblock) ids.push(node.attrs.id as string);
    return !node.isTextblock;
  });
  return ids;
}

function pasteEvent(data: Record<string, string>): ClipboardEvent {
  // jsdom has no ClipboardEvent; the editor only reads `clipboardData`.
  return Object.assign(new Event('paste'), { clipboardData: { getData: (kind: string) => data[kind] ?? '' } }) as unknown as ClipboardEvent;
}

/** What copying the selection puts on the clipboard. */
export function copySelection(editor: Editor): string {
  return editor.view.serializeForClipboard(editor.state.selection.content()).dom.innerHTML;
}

/** What cutting the selection puts on the clipboard, by type; the editor has acted on the selection as well. */
export function cutSelection(editor: Editor): Record<string, string> {
  const data: Record<string, string> = {};
  const clipboardData = { clearData: () => Object.keys(data).forEach((kind) => delete data[kind]), setData: (kind: string, value: string) => void (data[kind] = value) };
  editor.view.dom.dispatchEvent(Object.assign(new Event('cut', { bubbles: true, cancelable: true }), { clipboardData }));
  return data;
}

export function pasteHtml(editor: Editor, html: string): void {
  editor.view.pasteHTML(html, pasteEvent({ 'text/html': html }));
}

export function pasteText(editor: Editor, plain: string): void {
  editor.view.pasteText(plain, pasteEvent({ 'text/plain': plain }));
}

/** A drag event as the browser sends it; jsdom has no DragEvent and no drag data. */
function dragEvent(kind: 'dragstart' | 'drop', copyModifier: boolean): MouseEvent {
  const event = new MouseEvent(kind, { bubbles: true, cancelable: true, ctrlKey: copyModifier });
  const dataTransfer = { files: [], clearData: noop, setData: noop, getData: () => '' };
  return Object.assign(event, { dataTransfer });
}

/**
 * Drags the selection to `pos` with the mouse, as the browser reports it: the
 * drag starts without a modifier and the copy modifier (Ctrl) is held, or
 * not, when the text is dropped.
 */
export function dragSelectionTo(editor: Editor, pos: number, { copy }: { copy: boolean }): void {
  const { view } = editor;
  // jsdom has no layout to turn coordinates into a position.
  view.posAtCoords = () => ({ pos: view.state.selection.from, inside: -1, affinity: 0 });
  view.dom.dispatchEvent(dragEvent('dragstart', false));
  view.posAtCoords = () => ({ pos, inside: -1, affinity: 0 });
  view.dom.dispatchEvent(dragEvent('drop', copy));
}
