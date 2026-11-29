/**
 * The operations the application performs on a live editor.
 *
 * Everything that comes back from slow work (claim placements, proposed
 * replacements) arrives as an anchor and is applied only where the anchor
 * still resolves; the rest is reported as stale and the document is left
 * alone there.
 */
import type { Editor } from '@tiptap/core';
import { Slice, type Mark, type Node as ProseMirrorNode } from '@tiptap/pm/model';
import { EditorState, Selection } from '@tiptap/pm/state';

import { anchorFromRange, resolveAnchor, type Anchor, type StaleReason } from './anchors';
import { ensureBlockIds } from './blockIds';
import { markdownToDocument } from './markdown';
import { currentPresentation, presentAnnotations } from './plugins/annotationView';
import { ANNOTATION_DOM_ATTRIBUTE, ANNOTATION_ID_ATTRIBUTE } from './schema/annotations';
import { documentFromJSON } from './schema/schema';
import type { AnnotationKind, DocumentJSON } from './types';

export interface EditorSelection {
  /** Where the selection is, or `null` when it touches no text. */
  anchor: Anchor | null;
  /** The selected text, blocks separated by a line end. */
  text: string;
  empty: boolean;
}

export interface ClaimPlacement {
  claimId: string;
  anchor: Anchor;
}

export interface ApplyClaimsResult {
  applied: string[];
  stale: string[];
}

export type ReplaceResult = { status: 'replaced' } | { status: 'stale'; reason: StaleReason };

export interface SetDocumentOptions {
  /**
   * `reset` (the default) starts over: the new document is the baseline and
   * there is nothing to undo. `undoable` replaces the content as one step the
   * author can undo, and counts as a change.
   */
  history?: 'reset' | 'undoable';
}

function annotationMark(editor: Editor, kind: AnnotationKind, id: string): Mark {
  return editor.schema.mark(kind, { [ANNOTATION_ID_ATTRIBUTE[kind]]: id });
}

/** A stored document as a node of this editor's schema, every block with an id. Throws if it does not fit. */
function loadDocument(editor: Editor, json: DocumentJSON): ProseMirrorNode {
  return ensureBlockIds(documentFromJSON(json, editor.schema));
}

export function getSelection(editor: Editor): EditorSelection {
  const { doc, selection } = editor.state;
  const { from, to, empty } = selection;
  return { anchor: anchorFromRange(doc, from, to), text: doc.textBetween(from, to, '\n', '\n'), empty };
}

export function setDocument(editor: Editor, json: DocumentJSON, { history = 'reset' }: SetDocumentOptions = {}): void {
  const doc = loadDocument(editor, json);
  const { state, view } = editor;
  if (history === 'undoable') {
    const transaction = state.tr.replaceWith(0, state.doc.content.size, doc.content);
    view.dispatch(transaction.setSelection(Selection.atStart(transaction.doc)));
    return;
  }
  const presentation = currentPresentation(state);
  // A fresh state is the only way to drop the undo history along with the old content.
  view.updateState(EditorState.create({ doc, plugins: state.plugins }));
  // An ordinary transaction, so everything that listens for changes sees the new state.
  // A fresh state also starts every plugin over, so what the annotations are drawn with is handed on.
  const transaction = presentation ? presentAnnotations(view.state, presentation) : view.state.tr.setMeta('addToHistory', false);
  view.dispatch(transaction.setSelection(Selection.atStart(doc)));
}

/** Adds the blocks of `json` after the last block, as one undo step. The author's own text is not touched. */
export function appendDocument(editor: Editor, json: DocumentJSON): void {
  const { state, view } = editor;
  const appended = loadDocument(editor, json);
  view.dispatch(state.tr.insert(state.doc.content.size, appended.content).scrollIntoView());
}

export function addComment(editor: Editor, commentId: string): boolean {
  const { state, view } = editor;
  const { from, to, empty } = state.selection;
  const transaction = state.tr.addMark(from, to, annotationMark(editor, 'comment', commentId));
  if (empty || !transaction.docChanged) return false;
  view.dispatch(transaction);
  return true;
}

export function removeAnnotation(editor: Editor, kind: AnnotationKind, id: string): boolean {
  const { state, view } = editor;
  const transaction = state.tr.removeMark(0, state.doc.content.size, annotationMark(editor, kind, id));
  if (!transaction.docChanged) return false;
  view.dispatch(transaction);
  return true;
}

/** Whether `mark` sits on all the text of the range and on nothing outside it. */
function marksExactly(doc: ProseMirrorNode, mark: Mark, from: number, to: number): boolean {
  let exact = true;
  doc.descendants((node, pos) => {
    if (!node.isInline) return exact;
    const end = pos + node.nodeSize;
    const marked = mark.isInSet(node.marks);
    if (marked ? pos < from || end > to : pos < to && end > from) exact = false;
    return false;
  });
  return exact;
}

/**
 * Marks each claim where its anchor resolves. A claim placed again moves: its
 * old mark is removed. Placing claims is the result of a check, not something
 * the author did, so it is not a step in the undo history.
 */
export function applyClaims(editor: Editor, placements: readonly ClaimPlacement[]): ApplyClaimsResult {
  const { state, view } = editor;
  const transaction = state.tr.setMeta('addToHistory', false);
  const result: ApplyClaimsResult = { applied: [], stale: [] };

  for (const { claimId, anchor } of placements) {
    const resolution = resolveAnchor(transaction.doc, anchor);
    if (resolution.status === 'stale' || resolution.from === resolution.to) {
      result.stale.push(claimId);
      continue;
    }
    const mark = annotationMark(editor, 'claim', claimId);
    // A claim already in place is left alone, so a repeated check does not count as a change.
    if (!marksExactly(transaction.doc, mark, resolution.from, resolution.to)) {
      transaction.removeMark(0, transaction.doc.content.size, mark).addMark(resolution.from, resolution.to, mark);
    }
    result.applied.push(claimId);
  }
  if (transaction.docChanged) view.dispatch(transaction);
  return result;
}

/** The comments that cover all of a range; they stay on whatever replaces it. */
function commentsCovering(doc: ProseMirrorNode, from: number, to: number): Mark[] {
  let covering: Mark[] | null = null;
  doc.nodesBetween(from, to, (node) => {
    if (!node.isInline) return true;
    const comments = node.marks.filter((mark) => mark.type.name === 'comment');
    covering = covering === null ? comments : covering.filter((mark) => mark.isInSet(comments));
    return false;
  });
  return covering ?? [];
}

function openDepth(block: ProseMirrorNode | null): number {
  return block?.type.name === 'paragraph' ? 1 : 0;
}

/**
 * Replaces the anchored range with content read from Markdown, as one undo
 * step. Annotations on text outside the range are not touched; claims inside
 * it go with the text they described.
 */
export function replaceAnchor(editor: Editor, anchor: Anchor, markdown: string): ReplaceResult {
  const { state, view } = editor;
  const resolution = resolveAnchor(state.doc, anchor);
  if (resolution.status === 'stale') return resolution;

  const { from, to } = resolution;
  const transaction = state.tr;
  if (state.doc.resolve(from).parent.type.spec.code) {
    // Code has no formatting to read: the replacement is the text itself.
    transaction.insertText(markdown, from, to);
  } else {
    const comments = commentsCovering(state.doc, from, to);
    const replacement = editor.schema.nodeFromJSON(markdownToDocument(markdown));
    const only = replacement.childCount === 1 ? replacement.firstChild : null;
    if (only?.type.name === 'paragraph') transaction.replaceWith(from, to, only.content);
    else {
      const slice = new Slice(replacement.content, openDepth(replacement.firstChild), openDepth(replacement.lastChild));
      transaction.replaceRange(from, to, slice);
    }
    for (const comment of comments) transaction.addMark(from, transaction.mapping.map(to), comment);
  }
  view.dispatch(transaction);
  return { status: 'replaced' };
}

export function scrollToAnnotation(editor: Editor, kind: AnnotationKind, id: string): boolean {
  const attribute = ANNOTATION_DOM_ATTRIBUTE[kind];
  const element = [...editor.view.dom.querySelectorAll(`[${attribute}]`)].find((candidate) => candidate.getAttribute(attribute) === id);
  if (!element) return false;
  element.scrollIntoView({ block: 'center' });
  return true;
}
