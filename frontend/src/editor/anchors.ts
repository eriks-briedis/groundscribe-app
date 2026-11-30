/**
 * Anchors: how anything outside the editor points at text inside it.
 *
 * An anchor names a block by id, a range in that block's plain text, and the
 * text that was there. Work that takes time (a claim check, a proposed edit)
 * keeps the anchor it started from; when it comes back, the anchor resolves
 * only if that text is still there, so a late result can never land on text
 * the author has since changed.
 *
 * Plain text of a block: its text nodes in order, with each hard break
 * counted as one `\n`. Offsets are UTF-16 code units, like ProseMirror's.
 */
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';

import type { AnnotationKind } from './types';

export interface Anchor {
  blockId: string;
  start: number;
  end: number;
  quote: string;
}

export type StaleReason = 'block-missing' | 'text-changed';

export type AnchorResolution =
  | { status: 'resolved'; from: number; to: number; relocated: boolean }
  | { status: 'stale'; reason: StaleReason };

/** A stretch of the document, in positions. */
export interface TextSpan {
  from: number;
  to: number;
}

/**
 * A run of whole blocks: `from` is before the first, `to` after the last, and `contents` is the inside of each block,
 * which is where their text is replaced when the blocks are not neighbours.
 */
export type BlocksResolution = { status: 'resolved'; from: number; to: number; contents: readonly TextSpan[] } | { status: 'stale'; reason: StaleReason };

/** What separates the plain texts of consecutive blocks in a quote. */
export const BLOCK_SEPARATOR = '\n\n';

export interface ExtractedAnnotation {
  id: string;
  kind: AnnotationKind;
  /** The block and range of the first unbroken piece. */
  blockId: string;
  start: number;
  end: number;
  /** The text of every piece, in document order. */
  text: string;
}

function inlineText(node: ProseMirrorNode): string {
  return node.isText ? (node.text ?? '') : '\n';
}

export function blockText(block: ProseMirrorNode): string {
  return block.children.map(inlineText).join('');
}

interface LocatedBlock {
  block: ProseMirrorNode;
  /** The position of the block's first character. */
  contentStart: number;
}

function textBlocks(doc: ProseMirrorNode, from = 0, to = doc.content.size): LocatedBlock[] {
  const blocks: LocatedBlock[] = [];
  doc.nodesBetween(from, to, (node, pos) => {
    if (!node.isTextblock) return true;
    blocks.push({ block: node, contentStart: pos + 1 });
    return false;
  });
  return blocks;
}

/**
 * The anchor for a range of the document: its part in the first block where
 * it covers text. A range that only touches the end of a block, or passes
 * through empty blocks, is therefore anchored where the selected text starts.
 * A range that covers no text at all (a caret) is an empty anchor in its
 * first block. `null` when the range touches no text block.
 */
export function anchorFromRange(doc: ProseMirrorNode, from: number, to: number): Anchor | null {
  const parts = textBlocks(doc, from, to).map(({ block, contentStart }) => {
    const text = blockText(block);
    const start = Math.max(from - contentStart, 0);
    const end = Math.min(to - contentStart, text.length);
    return { blockId: block.attrs.id as string | null, start, end, quote: text.slice(start, end) };
  });
  const part = parts.find(({ quote }) => quote !== '') ?? parts[0];
  return part?.blockId ? { ...part, blockId: part.blockId } : null;
}

function occursOnce(text: string, quote: string): number | null {
  const at = text.indexOf(quote);
  return at >= 0 && text.indexOf(quote, at + 1) < 0 ? at : null;
}

/**
 * Where a passage that was quoted from the article is now, for work that needs the text and not the place: the
 * recorded range if it still reads as the quote, else the first place in its block that does. When its block no longer
 * holds it, it is found elsewhere only if the article has it in exactly one place: with two, which one the quote meant
 * is not known. `null` when there is no such place.
 */
export function locatePassage(doc: ProseMirrorNode, anchor: Anchor): TextSpan | null {
  if (anchor.quote === '') return null;
  const blocks = textBlocks(doc);
  const span = (contentStart: number, at: number): TextSpan => ({ from: contentStart + at, to: contentStart + at + anchor.quote.length });

  const own = blocks.find(({ block }) => block.attrs.id === anchor.blockId);
  if (own) {
    const text = blockText(own.block);
    const at = text.slice(anchor.start, anchor.end) === anchor.quote ? anchor.start : text.indexOf(anchor.quote);
    if (at >= 0) return span(own.contentStart, at);
  }

  const elsewhere = blocks
    .filter((other) => other !== own)
    .flatMap(({ block, contentStart }) => {
      const text = blockText(block);
      const found: TextSpan[] = [];
      for (let at = text.indexOf(anchor.quote); at >= 0; at = text.indexOf(anchor.quote, at + 1)) found.push(span(contentStart, at));
      return found;
    });
  return elsewhere.length === 1 ? (elsewhere[0] ?? null) : null;
}

/**
 * Where an anchor points now. It resolves when its block still exists and
 * holds the quoted text at the recorded place, or, if the offsets drifted,
 * exactly once somewhere else in the block. Otherwise it is stale.
 */
export function resolveAnchor(doc: ProseMirrorNode, anchor: Anchor): AnchorResolution {
  const located = textBlocks(doc).find(({ block }) => block.attrs.id === anchor.blockId);
  if (!located) return { status: 'stale', reason: 'block-missing' };

  const text = blockText(located.block);
  const { contentStart } = located;
  if (anchor.start <= anchor.end && anchor.end <= text.length && text.slice(anchor.start, anchor.end) === anchor.quote) {
    return { status: 'resolved', from: contentStart + anchor.start, to: contentStart + anchor.end, relocated: false };
  }
  const moved = anchor.quote === '' ? null : occursOnce(text, anchor.quote);
  if (moved === null) return { status: 'stale', reason: 'text-changed' };
  return { status: 'resolved', from: contentStart + moved, to: contentStart + moved + anchor.quote.length, relocated: true };
}

/**
 * Where a run of whole blocks is now. It resolves when the blocks still
 * exist, follow each other in this order, and their plain texts joined with a
 * blank line are the quote. Unless they are to be replaced `inPlace`, they must
 * also be siblings with nothing between them: paragraphs of different list items
 * are not a run that one replacement can take over.
 */
export function resolveBlocks(doc: ProseMirrorNode, blockIds: readonly string[], quote: string, inPlace = false): BlocksResolution {
  const blocks = textBlocks(doc);
  const first = blocks.findIndex(({ block }) => block.attrs.id === blockIds[0]);
  if (blockIds.length === 0 || first < 0) return { status: 'stale', reason: 'block-missing' };

  const run = blocks.slice(first, first + blockIds.length);
  if (run.length !== blockIds.length || run.some(({ block }, index) => block.attrs.id !== blockIds[index])) {
    return { status: 'stale', reason: 'block-missing' };
  }
  const adjacent = run.every(({ block, contentStart }, index) => {
    const next = run[index + 1];
    return next === undefined || contentStart - 1 + block.nodeSize === next.contentStart - 1;
  });
  const text = run.map(({ block }) => blockText(block)).join(BLOCK_SEPARATOR);
  const [head, tail] = [run[0], run[run.length - 1]];
  if ((!adjacent && !inPlace) || text !== quote || !head || !tail) return { status: 'stale', reason: 'text-changed' };
  return {
    status: 'resolved',
    from: head.contentStart - 1,
    to: tail.contentStart - 1 + tail.block.nodeSize,
    contents: run.map(({ block, contentStart }) => ({ from: contentStart, to: contentStart + block.content.size })),
  };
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

/**
 * Where the text of comments is now: from the first character any of them marks to the last, which must be in
 * one block and read as `quote`. The marks go wherever the text goes, so typing before it, or deleting a
 * repeat of it, cannot move this to another place the way an offset can.
 */
export function resolveCommentText(doc: ProseMirrorNode, commentIds: readonly string[], quote: string): AnchorResolution {
  const ranges = commentIds.flatMap((id) => commentRanges(doc, id));
  if (ranges.length === 0) return { status: 'stale', reason: 'block-missing' };
  const from = Math.min(...ranges.map((range) => range.from));
  const to = Math.max(...ranges.map((range) => range.to));
  if (!doc.resolve(from).sameParent(doc.resolve(to)) || doc.textBetween(from, to, '\n', '\n') !== quote) return { status: 'stale', reason: 'text-changed' };
  return { status: 'resolved', from, to, relocated: false };
}

/** Whether the position is in a code block, whose text has no formatting. */
export const inCode = (doc: ProseMirrorNode, pos: number): boolean => doc.resolve(pos).parent.type.spec.code === true;

/**
 * Where an edit's range is now: at the marks of the comments it answers, or where its anchor points when it answers
 * none. It is stale when the block has changed its kind since the edit was written, because `code` says what
 * the replacement is made of.
 */
export function resolveRange(doc: ProseMirrorNode, { anchor, code }: { anchor: Anchor; code: boolean }, commentIds: readonly string[]): AnchorResolution {
  const resolution = commentIds.length > 0 ? resolveCommentText(doc, commentIds, anchor.quote) : resolveAnchor(doc, anchor);
  if (resolution.status === 'resolved' && inCode(doc, resolution.from) !== code) return { status: 'stale', reason: 'text-changed' };
  return resolution;
}

const ANNOTATION_ATTRIBUTES: Record<string, { kind: AnnotationKind; attribute: string }> = {
  claim: { kind: 'claim', attribute: 'claimId' },
  comment: { kind: 'comment', attribute: 'commentId' },
};

interface OpenAnnotation extends ExtractedAnnotation {
  /** The document position where the first piece can still grow, or `null` once it was interrupted. */
  growsAt: number | null;
}

/**
 * Every annotation in the document, in order of first appearance. A mark
 * split by formatting or spread over blocks is one annotation: its text is
 * the pieces joined, its place is that of the first unbroken piece.
 */
export function extractAnnotations(doc: ProseMirrorNode): ExtractedAnnotation[] {
  const found = new Map<string, OpenAnnotation>();

  for (const { block, contentStart } of textBlocks(doc)) {
    const blockId = (block.attrs.id as string | null) ?? '';
    block.forEach((node, offset) => {
      const text = inlineText(node);
      for (const mark of node.marks) {
        const annotation = ANNOTATION_ATTRIBUTES[mark.type.name];
        if (!annotation) continue;
        const id = mark.attrs[annotation.attribute] as string;
        const key = `${annotation.kind}:${id}`;
        const known = found.get(key);
        if (!known) {
          const end = offset + text.length;
          found.set(key, { id, kind: annotation.kind, blockId, start: offset, end, text, growsAt: contentStart + end });
          continue;
        }
        known.text += text;
        if (known.growsAt === contentStart + offset) {
          known.end += text.length;
          known.growsAt += text.length;
        } else {
          known.growsAt = null;
        }
      }
    });
  }
  return [...found.values()].map(({ growsAt: _growsAt, ...annotation }) => annotation);
}
