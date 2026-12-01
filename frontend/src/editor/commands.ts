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
import { Fragment, type Mark, type Node as ProseMirrorNode } from '@tiptap/pm/model';
import { EditorState, Selection, type Transaction } from '@tiptap/pm/state';
import type { EditorView } from '@tiptap/pm/view';

import {
  anchorFromRange,
  blockText,
  BLOCK_SEPARATOR,
  commentRanges,
  inCode,
  locatePassage,
  resolveAnchor,
  resolveBlocks,
  resolveRange,
  type Anchor,
  type BlocksResolution,
  type StaleReason,
  type TextSpan,
} from './anchors';
import { ensureBlockIds } from './blockIds';
import { markdownToDocument, splitEdgeSpaces } from './markdown';
import { currentPresentation, presentAnnotations } from './plugins/annotationView';
import { flashPassage } from './plugins/passageFlash';
import { currentProposals, presentProposals, PROPOSAL_DOM_ATTRIBUTE } from './plugins/proposalView';
import { ANNOTATION_DOM_ATTRIBUTE, ANNOTATION_ID_ATTRIBUTE } from './schema/annotations';
import { alignBlocks, mergeRevision, type AlignmentCounts } from './revisionDiff';
import { documentFromJSON } from './schema/schema';
import { touchesTable } from './tableModel';
import type { AnnotationKind, DocumentJSON, EditorEdit } from './types';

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
  /** For whole blocks that need not be neighbours: each is replaced where it stands, by one block of the Markdown. */
  inPlace?: boolean;
}

/**
 * What a comment's mark stands for: text inside one block, or whole blocks (with the ids they had before).
 * Blocks that were replaced `inPlace` are put back the same way.
 */
export type CommentScope = { kind: 'range' } | { kind: 'blocks'; blockIds: readonly string[]; inPlace: boolean };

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

export interface ApplyRevisionResult extends AlignmentCounts {
  /** Blocks of the article that are still its own: unchanged, or moved, with their ids, claims and comments. */
  kept: number;
}

/**
 * Replaces the article by a revised one, as one undo step. The blocks the comparison calls the same, in place or
 * moved, stay the article's own nodes and keep their ids, claims and comments; every other block is the revision's.
 * Comments and claims whose text was rewritten go with it.
 */
export function applyRevision(editor: Editor, revised: DocumentJSON): ApplyRevisionResult {
  const { state, view } = editor;
  const next = loadDocument(editor, revised);
  const alignment = alignBlocks(state.doc, next);
  const merged = ensureBlockIds(mergeRevision(next, alignment));
  const transaction = state.tr.replaceWith(0, state.doc.content.size, merged.content);
  dispatchAsStep(view, transaction.setSelection(Selection.atStart(transaction.doc)).scrollIntoView());
  const { counts } = alignment;
  return { ...counts, kept: counts.unchanged + counts.moved };
}

export function addComment(editor: Editor, commentId: string): boolean {
  const { state, view } = editor;
  const { from, to, empty } = state.selection;
  const transaction = state.tr.addMark(from, to, annotationMark(editor, 'comment', commentId));
  if (empty || !transaction.docChanged) return false;
  view.dispatch(transaction);
  return true;
}

/**
 * Marks a passage as the text of a comment, where the anchor's text is now: at the recorded range, else in its block, else
 * elsewhere in the article. The answer is the text that was marked, or `null` when the article no longer has it.
 */
export function addCommentAt(editor: Editor, commentId: string, anchor: Anchor): string | null {
  const { state, view } = editor;
  const span = locatePassage(state.doc, anchor);
  if (!span) return null;
  view.dispatch(state.tr.addMark(span.from, span.to, annotationMark(editor, 'comment', commentId)));
  return state.doc.textBetween(span.from, span.to, '\n', '\n');
}

/** Draws the passage for a moment and scrolls to it. False when the article no longer has its text. */
export function showPassage(editor: Editor, anchor: Anchor): boolean {
  const span = locatePassage(editor.state.doc, anchor);
  if (!span) return false;
  flashPassage(editor.view, span);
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

/** One undo step of its own: not joined to the typing before it, nor to what is typed after. */
export function dispatchAsStep(view: EditorView, transaction: Transaction): void {
  view.dispatch(closeHistory(transaction));
  view.dispatch(closeHistory(view.state.tr));
}

/** The comments to leave on new text: those that covered all of what it replaces, and those the edit answers. */
export function carriedComments(editor: Editor, from: number, to: number, answered: readonly string[]): Mark[] {
  const covering = commentsCovering(editor.state.doc, from, to);
  const named = answered.map((id) => annotationMark(editor, 'comment', id));
  return [...covering, ...named.filter((mark) => !mark.isInSet(covering))];
}

/** What the Markdown of a model's edit makes. A pipe table in it stays text: models do not write tables, and the check of claims reads text. */
const modelDocument = (editor: Editor, markdown: string) => editor.schema.nodeFromJSON(markdownToDocument(markdown, { readTables: false }));

/**
 * Replaces text inside one block. In code the replacement is the text itself, which has no formatting to read;
 * elsewhere it is Markdown, and must read as one paragraph of inline content, or the block would be split.
 */
function replaceText(editor: Editor, { from, to }: TextSpan, replacement: string, { keepComments = [] }: ReplaceOptions): ReplaceResult {
  const { state, view } = editor;
  // A table is the writer's to change: no edit offered for the text is placed in one.
  if (touchesTable(state.doc, from, to)) return { status: 'stale', reason: 'text-changed' };
  const transaction = state.tr;
  const comments = carriedComments(editor, from, to, keepComments);
  if (inCode(state.doc, from)) {
    transaction.insertText(replacement, from, to);
  } else {
    const { before, core, after } = splitEdgeSpaces(replacement);
    const parsed = modelDocument(editor, core);
    const only = parsed.childCount === 1 ? parsed.firstChild : null;
    if (only?.type.name !== 'paragraph') return { status: 'stale', reason: 'text-changed' };
    const spaces = (text: string) => (text === '' ? [] : [editor.schema.text(text)]);
    transaction.replaceWith(from, to, Fragment.fromArray([...spaces(before), ...only.content.content, ...spaces(after)]));
  }
  // Inserted text does not take on a mark that does not grow, so what stays is put back.
  for (const comment of comments) transaction.addMark(from, transaction.mapping.map(to), comment);
  dispatchAsStep(view, transaction);
  return { status: 'replaced' };
}

/**
 * Replaces the anchored range with content read from Markdown, as one undo
 * step. Annotations on text outside the range are not touched; claims inside
 * it go with the text they described.
 */
export function replaceAnchor(editor: Editor, anchor: Anchor, markdown: string, options: ReplaceOptions = {}): ReplaceResult {
  const resolution = resolveAnchor(editor.state.doc, anchor);
  if (resolution.status === 'stale') return resolution;
  return replaceText(editor, resolution, markdown, options);
}

/** The blocks of the Markdown, wearing `ids` when each of them is a text block and there are as many as ids. */
function replacementBlocks(editor: Editor, markdown: string, ids?: readonly string[]): Fragment {
  const { content } = modelDocument(editor, markdown);
  const nodes = content.content;
  if (!ids || ids.length !== nodes.length || !nodes.every((node) => node.isTextblock)) return content;
  return Fragment.fromArray(nodes.map((node, index) => node.type.create({ ...node.attrs, id: ids[index] }, node.content, node.marks)));
}

/** Replaces whole blocks, `from` before the first and `to` after the last, by the blocks of the Markdown. */
function replaceWholeBlocks(editor: Editor, { from, to }: TextSpan, markdown: string, { keepComments = [] }: ReplaceOptions, ids?: readonly string[]): ReplaceResult {
  const { state, view } = editor;
  if (touchesTable(state.doc, from, to)) return { status: 'stale', reason: 'text-changed' };
  const comments = carriedComments(editor, from, to, keepComments);
  const transaction = state.tr.replaceWith(from, to, replacementBlocks(editor, markdown, ids));
  if (!transaction.docChanged) return { status: 'stale', reason: 'text-changed' };
  for (const comment of comments) transaction.addMark(from, transaction.mapping.map(to), comment);
  dispatchAsStep(view, transaction);
  return { status: 'replaced' };
}

/** What goes inside a block: the inline content of a block of the Markdown, or just its text where the block is code. */
function contentFor(editor: Editor, block: ProseMirrorNode, inside: boolean): Fragment {
  if (!inside) return block.content;
  const text = blockText(block);
  return text === '' ? Fragment.empty : Fragment.from(editor.schema.text(text));
}

/**
 * Replaces the inside of each block of a run, one block of the Markdown for each, and leaves the blocks
 * themselves alone: their kinds, attributes and ids, and the lists and quotes around them. How a run is
 * replaced when it reaches across them.
 */
function replaceInPlace(editor: Editor, { from, to, contents }: { from: number; to: number; contents: readonly TextSpan[] }, markdown: string, { keepComments = [] }: ReplaceOptions): ReplaceResult {
  const { state, view } = editor;
  const blocks = modelDocument(editor, markdown).content.content;
  if (blocks.length !== contents.length || !blocks.every((block) => block.isTextblock) || touchesTable(state.doc, from, to)) {
    return { status: 'stale', reason: 'text-changed' };
  }

  const comments = carriedComments(editor, from, to, keepComments);
  const transaction = state.tr;
  // From the last block back, so that what is replaced does not move what is still to be.
  for (let index = contents.length - 1; index >= 0; index -= 1) {
    const [span, block] = [contents[index], blocks[index]];
    if (span && block) transaction.replaceWith(span.from, span.to, contentFor(editor, block, inCode(state.doc, span.from)));
  }
  if (!transaction.docChanged) return { status: 'stale', reason: 'text-changed' };
  for (const comment of comments) transaction.addMark(from, transaction.mapping.map(to), comment);
  dispatchAsStep(view, transaction);
  return { status: 'replaced' };
}

function replaceResolvedBlocks(editor: Editor, resolution: Extract<BlocksResolution, { status: 'resolved' }>, markdown: string, options: ReplaceOptions): ReplaceResult {
  return options.inPlace ? replaceInPlace(editor, resolution, markdown, options) : replaceWholeBlocks(editor, resolution, markdown, options);
}

/**
 * Replaces a run of whole blocks, which must still be those of the quote, by
 * the blocks of the Markdown, as one undo step.
 */
export function replaceBlocks(editor: Editor, blockIds: readonly string[], quote: string, markdown: string, options: ReplaceOptions = {}): ReplaceResult {
  const resolution = resolveBlocks(editor.state.doc, blockIds, quote, options.inPlace);
  if (resolution.status === 'stale') return resolution;
  return replaceResolvedBlocks(editor, resolution, markdown, options);
}

/**
 * Places an offered edit in the article, as one undo step, if its text is still there. The marks of the
 * comments it answers stay on the new text.
 */
export function replaceProposal(editor: Editor, { target, replacement, commentIds }: EditorEdit): ReplaceResult {
  const options = { keepComments: commentIds };
  if (target.kind === 'blocks') return replaceBlocks(editor, target.blockIds, target.quote, replacement, { ...options, inPlace: target.inPlace });
  const resolution = resolveRange(editor.state.doc, target, commentIds);
  if (resolution.status === 'stale') return resolution;
  return replaceText(editor, resolution, replacement, options);
}

/** The inside of each text block between two positions. */
function blockContents(doc: ProseMirrorNode, from: number, to: number): TextSpan[] {
  const spans: TextSpan[] = [];
  doc.nodesBetween(from, to, (node, pos) => {
    if (!node.isTextblock) return true;
    spans.push({ from: pos + 1, to: pos + 1 + node.content.size });
    return false;
  });
  return spans;
}

/**
 * Replaces what a comment's mark covers with content read from Markdown, as
 * one undo step: how an accepted edit is taken back. The text must still be
 * `expected`, so work done on it since is never overwritten. With the scope
 * of blocks, the whole blocks the mark touches are replaced, and the new
 * blocks take the ids they had before the edit when there are as many, or
 * all of them are replaced in place when the edit was.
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
    return replaceText(editor, first, markdown, keep);
  }
  const span = { from: doc.resolve(first.from).before(), to: doc.resolve(last.to).after() };
  const contents = blockContents(doc, span.from, span.to);
  if (contents.map(({ from, to }) => doc.textBetween(from, to, '\n', '\n')).join(BLOCK_SEPARATOR) !== expected) return { status: 'stale', reason: 'text-changed' };
  return scope.inPlace ? replaceInPlace(editor, { ...span, contents }, markdown, keep) : replaceWholeBlocks(editor, span, markdown, keep, scope.blockIds);
}

/** Puts the caret after the selected text and focuses the editor, so writing goes on after the text and not over it. */
export function focusAfterSelection(editor: Editor): void {
  editor.commands.setTextSelection(editor.state.selection.to);
  editor.commands.focus();
}

/** Puts the caret at the start of an annotation's text and focuses the editor. False when the annotation is not in the document. */
export function focusAnnotation(editor: Editor, kind: AnnotationKind, id: string): boolean {
  const attribute = ANNOTATION_ID_ATTRIBUTE[kind];
  let start: number | null = null;
  editor.state.doc.descendants((node, pos) => {
    if (start !== null) return false;
    if (node.marks.some((mark) => mark.type.name === kind && mark.attrs[attribute] === id)) start = pos;
    return start === null;
  });
  if (start === null) return false;
  editor.chain().focus().setTextSelection(start).scrollIntoView().run();
  return true;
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
