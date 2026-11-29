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

/** A run of whole blocks: `from` is before the first, `to` after the last. */
export type BlocksResolution = { status: 'resolved'; from: number; to: number } | { status: 'stale'; reason: StaleReason };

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
 * exist, follow each other as siblings in this order, and their plain texts
 * joined with a blank line are the quote.
 */
export function resolveBlocks(doc: ProseMirrorNode, blockIds: readonly string[], quote: string): BlocksResolution {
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
  if (!adjacent || text !== quote || !head || !tail) return { status: 'stale', reason: 'text-changed' };
  return { status: 'resolved', from: head.contentStart - 1, to: tail.contentStart - 1 + tail.block.nodeSize };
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
