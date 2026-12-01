/**
 * How a revised article lines up with the article as it is.
 *
 * The unit is a text block (a paragraph, a heading, a block of code), a rule, or a whole table, with the lists
 * and quotations around it as part of what it is. A table is one unit because a revision never changes one:
 * the cells are the writer's, and a table that reads the same is kept whole, with its link to its source. Blocks that read the same in both are lined up by their
 * longest common subsequence; of the rest, a block that is gone from one place and stands unchanged in
 * another has moved; what is left in between is rewritten, added or removed. The review shows this
 * alignment and `applyRevision` uses it, so what the writer was shown is what happens to the article.
 */
import { Fragment, type Node as ProseMirrorNode } from '@tiptap/pm/model';

import { blockText } from './anchors';
import { documentFromJSON } from './schema/schema';
import type { DocumentJSON } from './types';
import { diffWords, type WordSegment } from './wordDiff';

export type UnitKind = 'paragraph' | 'heading' | 'codeBlock' | 'horizontalRule' | 'table';

/** One block of an article, as the alignment sees it. */
export interface BlockUnit {
  /** Its place among the blocks of its article, empty paragraphs included. */
  index: number;
  node: ProseMirrorNode;
  kind: UnitKind;
  /** A heading's level, else `null`. */
  level: number | null;
  /** How many lists and quotations it is inside. */
  depth: number;
  /** The plain text. A table's is its rows, one to a line, with its cells between bars. */
  text: string;
  /** Two blocks with the same signature read the same, with the same formatting, in the same kind of place. */
  signature: string;
  /** An empty paragraph, which Markdown does not write and so no revision holds. It is not compared. */
  blank: boolean;
}

export type DiffRow =
  /** The same block in the same place. */
  | { change: 'unchanged'; before: BlockUnit; after: BlockUnit }
  /** The same block in another place: this row is at the new one. */
  | { change: 'moved'; before: BlockUnit; after: BlockUnit }
  /** The place a moved block left. */
  | { change: 'moved-away'; before: BlockUnit; after: BlockUnit }
  | { change: 'removed'; before: BlockUnit }
  | { change: 'added'; after: BlockUnit }
  /** Rewritten in place. `words` says which words stayed; `format` that its kind, level or place differs. */
  | { change: 'changed'; before: BlockUnit; after: BlockUnit; words: WordSegment[]; format: boolean };

export interface AlignmentCounts {
  unchanged: number;
  moved: number;
  /** Rewritten in place. */
  rewritten: number;
  added: number;
  removed: number;
}

export interface BlockAlignment {
  rows: DiffRow[];
  counts: AlignmentCounts;
  before: BlockUnit[];
  after: BlockUnit[];
  /** For each block of the revision that is the article's own block, the index of that block in the article. */
  kept: ReadonlyMap<number, number>;
  /** Comments of the article none of whose text is in a block that is kept. */
  commentsLost: string[];
  /** Claims of the article none of whose text is in a block that is kept. */
  claimsLost: string[];
}

const isUnit = (node: ProseMirrorNode) => node.isTextblock || node.type.name === 'horizontalRule' || node.type.name === 'table';

const collapse = (text: string) => text.replace(/\s+/g, ' ');

function formatKey(node: ProseMirrorNode): string {
  const keys = node.marks.flatMap((mark) => {
    switch (mark.type.name) {
      case 'bold':
        return ['b'];
      case 'italic':
        return ['i'];
      case 'code':
        return ['c'];
      case 'link':
        return [`l:${String(mark.attrs.href)}`];
      default:
        return [];
    }
  });
  return keys.sort().join(',');
}

/** The text with its formatting, annotations left out and spacing made even: what a reader would call the same text. */
function inlineSignature(block: ProseMirrorNode, code: boolean): string {
  const runs: { key: string; text: string }[] = [];
  block.forEach((child) => {
    const key = child.isText ? formatKey(child) : 'break';
    const text = child.isText ? (child.text ?? '') : '\n';
    const last = runs[runs.length - 1];
    if (last?.key === key) last.text += text;
    else runs.push({ key, text });
  });
  if (code) return runs.map(({ text }) => text).join('');
  const normal = runs.map(({ key, text }) => ({ key, text: collapse(text) }));
  const first = normal[0];
  const last = normal[normal.length - 1];
  if (first) first.text = first.text.trimStart();
  if (last) last.text = last.text.trimEnd();
  return normal.map(({ key, text }) => `${key}\u0000${text}`).join('\u0001');
}

/** What a unit reads as and what tells it from another that reads the same: for a table, its cells row by row, its alignments left out. */
function unitContent(node: ProseMirrorNode, kind: UnitKind): { text: string; body: string } {
  if (kind === 'horizontalRule') return { text: '', body: '' };
  if (kind === 'table') {
    const rows = node.children.map((row) => row.children);
    return {
      text: rows.map((cells) => cells.map(blockText).join(' | ')).join('\n'),
      body: rows.map((cells) => cells.map((cell) => inlineSignature(cell, false)).join('\u0003')).join('\u0004'),
    };
  }
  return { text: blockText(node), body: inlineSignature(node, kind === 'codeBlock') };
}

function unitOf(node: ProseMirrorNode, path: string, index: number): BlockUnit {
  const kind = node.type.name as UnitKind;
  const level = kind === 'heading' ? (node.attrs.level as number) : null;
  const language = kind === 'codeBlock' ? String(node.attrs.language ?? '') : '';
  const { text, body } = unitContent(node, kind);
  return {
    index,
    node,
    kind,
    level,
    depth: path === '' ? 0 : path.split('>').filter((name) => name !== 'listItem').length,
    text,
    signature: [path, kind, level ?? '', language, body].join('\u0002'),
    blank: kind === 'paragraph' && text.trim() === '',
  };
}

/** The blocks of a document in reading order. */
export function blockUnits(doc: ProseMirrorNode): BlockUnit[] {
  const units: BlockUnit[] = [];
  const walk = (parent: ProseMirrorNode, path: string) => {
    parent.forEach((child) => {
      if (isUnit(child)) units.push(unitOf(child, path, units.length));
      else walk(child, path === '' ? child.type.name : `${path}>${child.type.name}`);
    });
  };
  walk(doc, '');
  return units;
}

/** Past this many cells the blocks are lined up from both ends only: a document this large is rewritten, not edited. */
const MAX_CELLS = 4_000_000;

/** Pairs of indices, in both sequences increasing, of a longest common subsequence of the signatures. */
function commonSubsequence(a: readonly string[], b: readonly string[]): [number, number][] {
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let endA = a.length;
  let endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA -= 1;
    endB -= 1;
  }
  const pairs: [number, number][] = [];
  for (let i = 0; i < start; i += 1) pairs.push([i, i]);

  const rows = endA - start;
  const columns = endB - start;
  if (rows > 0 && columns > 0 && (rows + 1) * (columns + 1) <= MAX_CELLS) {
    const width = columns + 1;
    const table = new Uint32Array((rows + 1) * width);
    for (let i = rows - 1; i >= 0; i -= 1) {
      for (let j = columns - 1; j >= 0; j -= 1) {
        const here = i * width + j;
        table[here] = a[start + i] === b[start + j] ? (table[here + width + 1] ?? 0) + 1 : Math.max(table[here + width] ?? 0, table[here + 1] ?? 0);
      }
    }
    let i = 0;
    let j = 0;
    while (i < rows && j < columns) {
      if (a[start + i] === b[start + j]) {
        pairs.push([start + i, start + j]);
        i += 1;
        j += 1;
      } else if ((table[(i + 1) * width + j] ?? 0) >= (table[i * width + j + 1] ?? 0)) {
        i += 1;
      } else {
        j += 1;
      }
    }
  }
  for (let k = 0; endA + k < a.length; k += 1) pairs.push([endA + k, endB + k]);
  return pairs;
}

/** Whether a block that is replaced by another is the same sort of block, so that the two read as one rewritten. */
const sameSort = (before: BlockUnit, after: BlockUnit) => before.kind === after.kind || before.text === after.text;

interface Hunk {
  /** The blocks of the article between two aligned ones, that no block of the revision matches. */
  gone: BlockUnit[];
  /** The blocks of the revision between the same two, that no block of the article matches. */
  coming: BlockUnit[];
}

function hunksOf(before: readonly BlockUnit[], after: readonly BlockUnit[], pairs: readonly [number, number][]) {
  const hunks: Hunk[] = [];
  let [i, j] = [0, 0];
  for (const [matchedBefore, matchedAfter] of [...pairs, [before.length, after.length] as const]) {
    hunks.push({ gone: before.slice(i, matchedBefore), coming: after.slice(j, matchedAfter) });
    [i, j] = [matchedBefore + 1, matchedAfter + 1];
  }
  return hunks;
}

/** Each gone block with the first block that came in elsewhere and reads exactly the same. */
function movedPairs(hunks: readonly Hunk[]): Map<BlockUnit, BlockUnit> {
  const taken = new Set<BlockUnit>();
  const moved = new Map<BlockUnit, BlockUnit>();
  const coming = hunks.flatMap((hunk) => hunk.coming);
  for (const gone of hunks.flatMap((hunk) => hunk.gone)) {
    const match = coming.find((candidate) => !taken.has(candidate) && candidate.signature === gone.signature);
    if (!match) continue;
    taken.add(match);
    moved.set(gone, match);
  }
  return moved;
}

function rowsOfHunk(hunk: Hunk, moved: ReadonlyMap<BlockUnit, BlockUnit>, arrivals: ReadonlyMap<BlockUnit, BlockUnit>): DiffRow[] {
  const replaced = hunk.gone.filter((unit) => !moved.has(unit));
  const incoming = hunk.coming.filter((unit) => !arrivals.has(unit));
  // Side by side in order, as far as they are the same sort of block.
  const partner = new Map<BlockUnit, BlockUnit>();
  replaced.slice(0, incoming.length).forEach((before, index) => {
    const after = incoming[index];
    if (after && sameSort(before, after)) partner.set(after, before);
  });
  const paired = new Set(partner.values());

  const rows: DiffRow[] = [];
  for (const before of hunk.gone) {
    const after = moved.get(before);
    if (after) rows.push({ change: 'moved-away', before, after });
    else if (!paired.has(before)) rows.push({ change: 'removed', before });
  }
  for (const after of hunk.coming) {
    const origin = arrivals.get(after);
    const before = partner.get(after);
    if (origin) rows.push({ change: 'moved', before: origin, after });
    else if (before) {
      const format = before.kind !== after.kind || before.level !== after.level || before.depth !== after.depth;
      rows.push({ change: 'changed', before, after, words: diffWords(before.text, after.text), format });
    } else rows.push({ change: 'added', after });
  }
  return rows;
}

function annotationIds(units: readonly BlockUnit[], mark: 'comment' | 'claim'): Set<string> {
  const attribute = mark === 'comment' ? 'commentId' : 'claimId';
  const ids = new Set<string>();
  for (const { node } of units) {
    node.descendants((child) => {
      for (const each of child.marks) if (each.type.name === mark) ids.add(String(each.attrs[attribute]));
    });
  }
  return ids;
}

/** The annotations that have text in `units` and none in `kept`. */
function lostFrom(all: readonly BlockUnit[], kept: readonly BlockUnit[], mark: 'comment' | 'claim'): string[] {
  const staying = annotationIds(kept, mark);
  return [...annotationIds(all, mark)].filter((id) => !staying.has(id));
}

/** Lines the blocks of a revised article up with those of the article as it is. */
export function alignBlocks(current: ProseMirrorNode, revised: ProseMirrorNode): BlockAlignment {
  const before = blockUnits(current);
  const after = blockUnits(revised);
  const comparedBefore = before.filter(({ blank }) => !blank);
  const comparedAfter = after.filter(({ blank }) => !blank);

  const pairs = commonSubsequence(
    comparedBefore.map(({ signature }) => signature),
    comparedAfter.map(({ signature }) => signature),
  );
  const hunks = hunksOf(comparedBefore, comparedAfter, pairs);
  const moved = movedPairs(hunks);
  const arrivals = new Map([...moved].map(([gone, arrived]) => [arrived, gone]));

  const kept = new Map<number, number>();
  const rows: DiffRow[] = [];
  hunks.forEach((hunk, index) => {
    rows.push(...rowsOfHunk(hunk, moved, arrivals));
    const pair = pairs[index];
    const [b, a] = pair ? [comparedBefore[pair[0]], comparedAfter[pair[1]]] : [];
    if (b && a) {
      kept.set(a.index, b.index);
      rows.push({ change: 'unchanged', before: b, after: a });
    }
  });
  for (const [gone, arrived] of moved) kept.set(arrived.index, gone.index);

  const count = (change: DiffRow['change']) => rows.filter((row) => row.change === change).length;
  const keptBefore = new Set(kept.values());
  const staying = before.filter(({ index }) => keptBefore.has(index));
  return {
    rows,
    counts: { unchanged: count('unchanged'), moved: count('moved'), rewritten: count('changed'), added: count('added'), removed: count('removed') },
    before,
    after,
    kept,
    commentsLost: lostFrom(before, staying, 'comment'),
    claimsLost: lostFrom(before, staying, 'claim'),
  };
}

/**
 * The revised article, with the article's own blocks where the alignment says a block is kept: those
 * carry their ids, claims and comments into it. Everything else is the revision's.
 */
export function mergeRevision(revised: ProseMirrorNode, alignment: BlockAlignment): ProseMirrorNode {
  let next = 0;
  const own = (index: number) => {
    const at = alignment.kept.get(index);
    return at === undefined ? undefined : alignment.before[at]?.node;
  };
  const rebuild = (parent: ProseMirrorNode): ProseMirrorNode => {
    const children: ProseMirrorNode[] = [];
    parent.forEach((child) => {
      if (isUnit(child)) {
        children.push(own(next) ?? child);
        next += 1;
      } else {
        children.push(rebuild(child));
      }
    });
    return parent.copy(Fragment.fromArray(children));
  };
  return rebuild(revised);
}

/** The same for two stored documents, which is what the review has. */
export function compareDocuments(current: DocumentJSON, revised: DocumentJSON): BlockAlignment {
  return alignBlocks(documentFromJSON(current), documentFromJSON(revised));
}
