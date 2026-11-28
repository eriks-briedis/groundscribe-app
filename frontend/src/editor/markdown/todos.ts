/**
 * Dropping visible TODO markers from an export.
 *
 * The rule, in full: a line of a paragraph is a TODO marker when its text,
 * ignoring leading whitespace, starts with `TODO:` (upper case, with the
 * colon). Lines are the parts of a paragraph between hard breaks.
 *
 * - A marker line is removed; a paragraph left with no lines is removed.
 * - A list item whose first paragraph is removed goes with everything in it.
 * - A list or quotation left empty is removed.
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

function paragraphWithoutTodos(paragraph: ProseMirrorNode): ProseMirrorNode | null {
  const lines = linesOf(paragraph);
  const kept = lines.filter((line) => !isTodoLine(line));
  if (kept.length === lines.length) return paragraph;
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
