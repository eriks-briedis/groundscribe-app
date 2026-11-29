/**
 * The operations the application performs on a live editor.
 *
 * Everything that comes back from slow work (claim placements, proposed
 * replacements) arrives as an anchor and is applied only where the anchor
 * still resolves; the rest is reported as stale and the document is left
 * alone there.
 */
import type { Editor } from '@tiptap/core';
import { closeHistory } from '@tiptap/pm/history';
import { Fragment, Slice, type Mark, type Node as ProseMirrorNode } from '@tiptap/pm/model';
import { EditorState, Selection, type Transaction } from '@tiptap/pm/state';
import type { EditorView } from '@tiptap/pm/view';

import { anchorFromRange, blockText, BLOCK_SEPARATOR, resolveAnchor, resolveBlocks, type Anchor, type StaleReason } from './anchors';
import { ensureBlockIds } from './blockIds';
import { markdownToDocument } from './markdown';
import { currentPresentation, presentAnnotations } from './plugins/annotationView';
import { currentProposals, presentProposals, PROPOSAL_DOM_ATTRIBUTE } from './plugins/proposalView';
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

export interface ReplaceOptions {
  /** Comments the edit answers. Their marks stay on the new text, even where they covered only part of what was replaced. */
  keepComments?: readonly string[];
}

/** What a comment's mark stands for: text inside one block, or whole blocks (with the ids they had before). */
export type CommentScope = { kind: 'range' } | { kind: 'blocks'; blockIds: readonly string[] };

/** A stretch of the document, in positions. */
export interface TextSpan {
  from: number;
  to: number;
}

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
  const proposals = currentProposals(state);
  // A fresh state is the only way to drop the undo history along with the old content.
  view.updateState(EditorState.create({ doc, plugins: state.plugins }));
  // An ordinary transaction, so everything that listens for changes sees the new state.
  // A fresh state also starts every plugin over, so what the annotations and proposals are drawn with is handed on.
  const transaction = presentation ? presentAnnotations(view.state, presentation) : view.state.tr.setMeta('addToHistory', false);
  if (proposals) presentProposals(transaction, proposals);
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

/** One undo step of its own: not joined to the typing before it, nor to what is typed after. */
function dispatchAsStep(view: EditorView, transaction: Transaction): void {
  view.dispatch(closeHistory(transaction));
  view.dispatch(closeHistory(view.state.tr));
}

/** The comments to leave on new text: those that covered all of what it replaces, and those the edit answers. */
function carriedComments(editor: Editor, from: number, to: number, answered: readonly string[]): Mark[] {
  const covering = commentsCovering(editor.state.doc, from, to);
  const named = answered.map((id) => annotationMark(editor, 'comment', id));
  return [...covering, ...named.filter((mark) => !mark.isInSet(covering))];
}

/** Replaces text inside one block with content read from Markdown. */
function replaceText(editor: Editor, { from, to }: TextSpan, markdown: string, { keepComments = [] }: ReplaceOptions): void {
  const { state, view } = editor;
  const transaction = state.tr;
  if (state.doc.resolve(from).parent.type.spec.code) {
    // Code has no formatting to read: the replacement is the text itself.
    transaction.insertText(markdown, from, to);
  } else {
    const comments = carriedComments(editor, from, to, keepComments);
    const replacement = editor.schema.nodeFromJSON(markdownToDocument(markdown));
    const only = replacement.childCount === 1 ? replacement.firstChild : null;
    if (only?.type.name === 'paragraph') transaction.replaceWith(from, to, only.content);
    else {
      const slice = new Slice(replacement.content, openDepth(replacement.firstChild), openDepth(replacement.lastChild));
      transaction.replaceRange(from, to, slice);
    }
    for (const comment of comments) transaction.addMark(from, transaction.mapping.map(to), comment);
  }
  dispatchAsStep(view, transaction);
}

/**
 * Replaces the anchored range with content read from Markdown, as one undo
 * step. Annotations on text outside the range are not touched; claims inside
 * it go with the text they described.
 */
export function replaceAnchor(editor: Editor, anchor: Anchor, markdown: string, options: ReplaceOptions = {}): ReplaceResult {
  const resolution = resolveAnchor(editor.state.doc, anchor);
  if (resolution.status === 'stale') return resolution;
  replaceText(editor, resolution, markdown, options);
  return { status: 'replaced' };
}

/** The blocks of the Markdown, wearing `ids` when each of them is a text block and there are as many as ids. */
function replacementBlocks(editor: Editor, markdown: string, ids?: readonly string[]): Fragment {
  const { content } = editor.schema.nodeFromJSON(markdownToDocument(markdown));
  const nodes = content.content;
  if (!ids || ids.length !== nodes.length || !nodes.every((node) => node.isTextblock)) return content;
  return Fragment.fromArray(nodes.map((node, index) => node.type.create({ ...node.attrs, id: ids[index] }, node.content, node.marks)));
}

/** Replaces whole blocks, `from` before the first and `to` after the last, by the blocks of the Markdown. */
function replaceWholeBlocks(editor: Editor, { from, to }: TextSpan, markdown: string, { keepComments = [] }: ReplaceOptions, ids?: readonly string[]): ReplaceResult {
  const { state, view } = editor;
  const comments = carriedComments(editor, from, to, keepComments);
  const transaction = state.tr.replaceWith(from, to, replacementBlocks(editor, markdown, ids));
  if (!transaction.docChanged) return { status: 'stale', reason: 'text-changed' };
  for (const comment of comments) transaction.addMark(from, transaction.mapping.map(to), comment);
  dispatchAsStep(view, transaction);
  return { status: 'replaced' };
}

/**
 * Replaces a run of whole blocks, which must still be those of the quote, by
 * the blocks of the Markdown, as one undo step.
 */
export function replaceBlocks(editor: Editor, blockIds: readonly string[], quote: string, markdown: string, options: ReplaceOptions = {}): ReplaceResult {
  const resolution = resolveBlocks(editor.state.doc, blockIds, quote);
  if (resolution.status === 'stale') return resolution;
  return replaceWholeBlocks(editor, resolution, markdown, options);
}

/** The pieces of text a comment's mark covers now, in order: one for each unbroken run in a block. */
export function commentRanges(doc: ProseMirrorNode, commentId: string): TextSpan[] {
  const ranges: TextSpan[] = [];
  doc.descendants((node, pos) => {
    if (!node.isInline) return true;
    if (!node.marks.some((mark) => mark.type.name === 'comment' && mark.attrs.commentId === commentId)) return false;
    const last = ranges[ranges.length - 1];
    if (last && last.to === pos) last.to = pos + node.nodeSize;
    else ranges.push({ from: pos, to: pos + node.nodeSize });
    return false;
  });
  return ranges;
}

/** The plain texts of the text blocks between two positions, joined as a quote of blocks is. */
function blocksTextBetween(doc: ProseMirrorNode, from: number, to: number): string {
  const texts: string[] = [];
  doc.nodesBetween(from, to, (node) => {
    if (!node.isTextblock) return true;
    texts.push(blockText(node));
    return false;
  });
  return texts.join(BLOCK_SEPARATOR);
}

/**
 * Replaces what a comment's mark covers with content read from Markdown, as
 * one undo step: how an accepted edit is taken back. The text must still be
 * `expected`, so work done on it since is never overwritten. With the scope
 * of blocks, the whole blocks the mark touches are replaced, and the new
 * blocks take the ids they had before the edit when there are as many.
 */
export function replaceComment(editor: Editor, commentId: string, markdown: string, scope: CommentScope, expected: string): ReplaceResult {
  const { doc } = editor.state;
  const ranges = commentRanges(doc, commentId);
  const first = ranges[0];
  const last = ranges[ranges.length - 1];
  if (!first || !last) return { status: 'stale', reason: 'block-missing' };

  const keep = { keepComments: [commentId] };
  if (scope.kind === 'range') {
    if (ranges.length > 1 || doc.textBetween(first.from, first.to, '\n', '\n') !== expected) return { status: 'stale', reason: 'text-changed' };
    replaceText(editor, first, markdown, keep);
    return { status: 'replaced' };
  }
  const span = { from: doc.resolve(first.from).before(), to: doc.resolve(last.to).after() };
  if (blocksTextBetween(doc, span.from, span.to) !== expected) return { status: 'stale', reason: 'text-changed' };
  return replaceWholeBlocks(editor, span, markdown, keep, scope.blockIds);
}

/** Puts the caret after the selected text and focuses the editor, so writing goes on after the text and not over it. */
export function focusAfterSelection(editor: Editor): void {
  editor.commands.setTextSelection(editor.state.selection.to);
  editor.commands.focus();
}

export function scrollToAnnotation(editor: Editor, kind: AnnotationKind, id: string): boolean {
  const attribute = ANNOTATION_DOM_ATTRIBUTE[kind];
  const element = [...editor.view.dom.querySelectorAll(`[${attribute}]`)].find((candidate) => candidate.getAttribute(attribute) === id);
  if (!element) return false;
  element.scrollIntoView({ block: 'center' });
  return true;
}

/** Brings a drawn proposal into view. False when it is not drawn. */
export function scrollToProposal(editor: Editor, proposalId: string): boolean {
  const element = editor.view.dom.querySelector(`[${PROPOSAL_DOM_ATTRIBUTE}="${CSS.escape(proposalId)}"]`);
  if (!element) return false;
  element.scrollIntoView({ block: 'center' });
  return true;
}
