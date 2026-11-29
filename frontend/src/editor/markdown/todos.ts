/**
 * Dropping visible TODO markers from an export, and counting them.
 *
 * There are two kinds of marker, both in paragraphs, list items and quotations.
 *
 * A marker line: a line of a paragraph whose text, ignoring leading whitespace,
 * starts with `TODO:` (upper case, with the colon). Lines are the parts of a
 * paragraph between hard breaks.
 *
 * - A marker line is removed; a paragraph left with no lines is removed.
 * - A list item whose first paragraph is removed goes with everything in it.
 * - A list or quotation left empty is removed.
 *
 * A bracketed marker: `[TODO: …]` anywhere in a line, as a draft writes one
 * where a fact is missing. It runs from the `[` to the `]` that closes it,
 * counting brackets inside, and is removed together with the one space before
 * it (or, at the start of a line, the one after it). It is not one inside code or
 * as the text of a link, and a bracket that is never closed starts none. A line
 * that held nothing else is removed like a marker line.
 *
 * Headings, code blocks and a `TODO:` in the middle of a line are kept.
 */
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';

const TODO_MARKER = /^\s*TODO:/;

function linesOf(paragraph: ProseMirrorNode): ProseMirrorNode[][] {
  const lines: ProseMirrorNode[][] = [[]];
  paragraph.forEach((child) => {
    if (child.type.name === 'hardBreak') lines.push([]);
    else lines[lines.length - 1]?.push(child);
  });
  return lines;
}

function isTodoLine(line: readonly ProseMirrorNode[]): boolean {
  return TODO_MARKER.test(line.map((node) => node.text ?? '').join(''));
}

const BRACKET_MARKER = '[TODO:';

/** Text that is code or the text of a link is not searched for markers. */
const isLiteral = (node: ProseMirrorNode): boolean => node.marks.some((mark) => mark.type.name === 'code' || mark.type.name === 'link');

/** The line as one string, and for each of its characters whether a marker may not start or end in it. */
function flattened(line: readonly ProseMirrorNode[]): { text: string; literal: boolean[] } {
  let text = '';
  const literal: boolean[] = [];
  for (const node of line) {
    const part = node.isText ? (node.text ?? '') : '\uFFFC';
    text += part;
    literal.push(...Array.from({ length: part.length }, () => !node.isText || isLiteral(node)));
  }
  return { text, literal };
}

/** Where the bracket opened at `start` closes, as the index after it, or `null` when it never does. */
function closedAt(text: string, literal: readonly boolean[], start: number): number | null {
  let depth = 0;
  for (let index = start; index < text.length; index += 1) {
    if (literal[index]) continue;
    if (text[index] === '[') depth += 1;
    else if (text[index] === ']' && (depth -= 1) === 0) return index + 1;
  }
  return null;
}

/** The stretches of the line that go with its bracketed markers, as `[from, to)` in characters. */
function markerSpans(line: readonly ProseMirrorNode[]): [number, number][] {
  const { text, literal } = flattened(line);
  const spans: [number, number][] = [];
  let index = 0;
  while (index < text.length) {
    const end = text.startsWith(BRACKET_MARKER, index) && !literal.slice(index, index + BRACKET_MARKER.length).some(Boolean) ? closedAt(text, literal, index) : null;
    if (end === null) {
      index += 1;
      continue;
    }
    const spaceBefore = index > 0 && text[index - 1] === ' ' && !literal[index - 1] && spans.at(-1)?.[1] !== index;
    const spaceAfter = index === 0 && text[end] === ' ' && !literal[end];
    spans.push([spaceBefore ? index - 1 : index, spaceAfter ? end + 1 : end]);
    index = end;
  }
  return spans;
}

/** The line without its bracketed markers: the line itself when it has none, `null` when they were all there was of it. */
function withoutBracketMarkers(line: ProseMirrorNode[]): ProseMirrorNode[] | null {
  const spans = markerSpans(line);
  if (spans.length === 0) return line;
  const removed = (at: number) => spans.some(([from, to]) => at >= from && at < to);
  let at = 0;
  const kept = line.flatMap((node) => {
    const start = at;
    at += node.isText ? (node.text ?? '').length : 1;
    if (!node.isText) return removed(start) ? [] : [node];
    // Characters are counted in UTF-16 code units, as the spans are.
    const text = (node.text ?? '').split('').filter((_unit, offset) => !removed(start + offset)).join('');
    return text === '' ? [] : [node.type.schema.text(text, node.marks)];
  });
  return kept.every((node) => node.isText && node.text?.trim() === '') ? null : kept;
}

/** The bracketed markers in the line; those that sit in a marker line are counted with it. */
const bracketMarkers = (line: readonly ProseMirrorNode[]): number => (isTodoLine(line) ? 0 : markerSpans(line).length);

function paragraphWithoutTodos(paragraph: ProseMirrorNode): ProseMirrorNode | null {
  const kept: ProseMirrorNode[][] = [];
  let changed = false;
  for (const line of linesOf(paragraph)) {
    const cleaned = isTodoLine(line) ? null : withoutBracketMarkers(line);
    if (cleaned !== line) changed = true;
    if (cleaned !== null) kept.push(cleaned);
  }
  if (!changed) return paragraph;
  if (kept.length === 0) return null;
  const hardBreak = paragraph.type.schema.nodes.hardBreak;
  if (!hardBreak) throw new Error('The schema has no hard break');
  const content = kept.flatMap((line, index) => (index === 0 ? line : [hardBreak.create(), ...line]));
  return paragraph.type.create(paragraph.attrs, content);
}

/** The node without its TODO markers, or `null` when nothing of it is left. */
function nodeWithoutTodos(node: ProseMirrorNode): ProseMirrorNode | null {
  if (node.type.name === 'paragraph') return paragraphWithoutTodos(node);
  if (node.isTextblock || node.isLeaf) return node;

  const children: ProseMirrorNode[] = [];
  let firstRemoved = false;
  node.forEach((child, _offset, index) => {
    const kept = nodeWithoutTodos(child);
    if (kept) children.push(kept);
    else if (index === 0) firstRemoved = true;
  });
  if (children.length === 0 || (node.type.name === 'listItem' && firstRemoved)) return null;
  return node.type.create(node.attrs, children);
}

export function withoutTodos(doc: ProseMirrorNode): ProseMirrorNode {
  return nodeWithoutTodos(doc) ?? doc.type.create(null, doc.type.schema.nodes.paragraph?.create());
}

/** How many TODO markers the document holds: marker lines and bracketed markers, in paragraphs. */
export function countTodos(doc: ProseMirrorNode): number {
  let count = 0;
  doc.descendants((node) => {
    if (node.type.name !== 'paragraph') return !node.isTextblock;
    for (const line of linesOf(node)) count += isTodoLine(line) ? 1 : bracketMarkers(line);
    return false;
  });
  return count;
}
