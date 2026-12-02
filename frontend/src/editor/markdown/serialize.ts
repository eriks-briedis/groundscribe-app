/**
 * Document to Markdown.
 *
 * Written against the schema, block by block; `inline.ts` handles the text
 * inside a block. Annotation marks and block ids are never written. The
 * output is chosen so that reading it back gives the same document; where
 * Markdown has no form for something, the loss is listed in
 * `docs/document-format.md`:
 * - an empty paragraph is not written, except as the only content of a list
 *   item or quotation;
 * - a hard break that ends a paragraph is not written;
 * - a heading is one line, so a line end in it is written as a space;
 * - an ordered list starting below 1, or at a number that is not whole, starts at 1;
 * - a table is written as a pipe table without the link to its source, and the comments on its cells after it.
 */
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';

import { documentFromJSON } from '../schema/schema';
import { alignmentsOf, cellAt, cellPosition } from '../tableModel';
import type { DocumentJSON } from '../types';
import { inlineToMarkdown, textToMarkdown, type InlineFormat, type InlineRun } from './inline';
import { countTodos, withoutTodos } from './todos';

export interface MarkdownExportOptions {
  /** Footnote text by claim id. A claim with an entry gets a numbered reference after its text. */
  footnotes?: Record<string, string>;
  /** Comment text by comment id, written as a hidden HTML comment after the block it starts in. */
  comments?: Record<string, string>;
  /** When false, visible TODO markers are left out (see `todos.ts`). Default true. */
  includeTodos?: boolean;
}

interface ExportNotes {
  /** Footnote numbers to write, keyed by the position where a claim's last text ends. */
  references: Map<number, number[]>;
  /** Footnote texts in number order. */
  footnotes: string[];
  /** Comment texts, keyed by the position of the block they are written after. */
  comments: Map<number, string[]>;
}

function append<Key, Value>(map: Map<Key, Value[]>, key: Key, value: Value): void {
  map.set(key, [...(map.get(key) ?? []), value]);
}

function hasEntry(record: Record<string, string> | undefined, id: string): record is Record<string, string> {
  return record !== undefined && Object.hasOwn(record, id);
}

function collectNotes(doc: ProseMirrorNode, options: MarkdownExportOptions): ExportNotes {
  const claimOrder: string[] = [];
  const claimEnd = new Map<string, number>();
  const seenComments = new Set<string>();
  const notes: ExportNotes = { references: new Map(), footnotes: [], comments: new Map() };

  doc.descendants((node, pos, parent) => {
    if (!node.isText || !parent) return true;
    for (const mark of node.marks) {
      const claimId = mark.type.name === 'claim' ? (mark.attrs.claimId as string) : null;
      if (claimId !== null && hasEntry(options.footnotes, claimId)) {
        if (!claimEnd.has(claimId)) claimOrder.push(claimId);
        claimEnd.set(claimId, pos + node.nodeSize);
      }
      const commentId = mark.type.name === 'comment' ? (mark.attrs.commentId as string) : null;
      if (commentId !== null && hasEntry(options.comments, commentId) && !seenComments.has(commentId)) {
        seenComments.add(commentId);
        // A comment on a cell is written after the table, which is the block it is in.
        const cell = cellAt(doc.resolve(pos));
        append(notes.comments, cell ? cell.pos : doc.resolve(pos).before(), options.comments[commentId] ?? '');
      }
    }
    return false;
  });

  claimOrder.forEach((claimId, index) => {
    append(notes.references, claimEnd.get(claimId) ?? -1, index + 1);
    notes.footnotes.push(options.footnotes?.[claimId] ?? '');
  });
  return notes;
}

function formatOf(node: ProseMirrorNode): InlineFormat {
  const has = (name: string) => node.marks.some((mark) => mark.type.name === name);
  const link = node.marks.find((mark) => mark.type.name === 'link');
  return { href: (link?.attrs.href as string | undefined) ?? null, bold: has('bold'), italic: has('italic'), code: has('code') };
}

function sameFormat(a: InlineFormat, b: InlineFormat): boolean {
  return a.href === b.href && a.bold === b.bold && a.italic === b.italic && a.code === b.code;
}

/** The inline content of a block as runs of equally formatted text, annotation marks ignored. */
function runsOf(block: ProseMirrorNode, blockPos: number, notes: ExportNotes): InlineRun[] {
  const runs: InlineRun[] = [];
  const addText = (text: string, format: InlineFormat) => {
    const last = runs[runs.length - 1];
    if (last?.kind === 'text' && last.footnotes.length === 0 && sameFormat(last.format, format)) {
      runs[runs.length - 1] = { ...last, text: last.text + text };
    } else {
      runs.push({ kind: 'text', text, format, footnotes: [] });
    }
  };

  block.forEach((child, offset) => {
    if (!child.isText) {
      runs.push({ kind: 'break' });
      return;
    }
    const format = formatOf(child);
    // A line end inside text can only be written as a hard break.
    (child.text ?? '').split('\n').forEach((part, index) => {
      if (index > 0) runs.push({ kind: 'break' });
      if (part !== '') addText(part, format);
    });
    const references = notes.references.get(blockPos + 1 + offset + child.nodeSize);
    const last = runs[runs.length - 1];
    if (references && last?.kind === 'text') runs[runs.length - 1] = { ...last, footnotes: references };
  });
  return runs;
}

const BULLETS = ['-', '*', '+'] as const;
type ListDelimiter = (typeof BULLETS)[number] | '.' | ')';

interface BlockContext {
  notes: ExportNotes;
  /** The marker of the list item this block opens, when it sits on the marker's line. */
  besideMarker: ListDelimiter | null;
  /** The delimiter of a list directly before this block, which a new list must not repeat. */
  previousList: ListDelimiter | null;
}

function fenced(node: ProseMirrorNode): string[] {
  const text = node.textContent;
  const longestRun = Math.max(2, ...(text.match(/`+/g) ?? []).map((run) => run.length));
  const fence = '`'.repeat(longestRun + 1);
  const language = node.attrs.language as string | null;
  // An info string cannot hold a backtick, and only its first word is the language. One with a pipe would make the
  // fence line read as the header row of a table.
  const info = language && /^[^\s`|]+$/.test(language) ? language : '';
  return [fence + info, ...(text === '' ? [] : text.split('\n')), fence];
}

function prefixed(lines: readonly string[], first: string, rest: string): string[] {
  return lines.map((line, index) => {
    const prefix = index === 0 ? first : rest;
    return line === '' ? prefix.trimEnd() : prefix + line;
  });
}

/** A nested list written directly under its item's paragraph must be able to interrupt that paragraph. */
function canFollowParagraphDirectly(list: ProseMirrorNode): boolean {
  const firstParagraph = list.firstChild?.firstChild;
  const startsAtOne = list.type.name === 'bulletList' || firstNumber(list) === 1;
  return startsAtOne && firstParagraph !== undefined && firstParagraph !== null && firstParagraph.childCount > 0;
}

function isList(node: ProseMirrorNode | null | undefined): node is ProseMirrorNode {
  return node?.type.name === 'bulletList' || node?.type.name === 'orderedList';
}

/** An item that can be written without blank lines: a paragraph, optionally with a nested list under it. */
function isCompactItem(item: ProseMirrorNode, itemPos: number, notes: ExportNotes): boolean {
  const [paragraph, nested] = [item.child(0), item.maybeChild(1)];
  if (item.childCount > 2 || notes.comments.has(itemPos + 1)) return false;
  if (!nested) return true;
  return paragraph.childCount > 0 && isList(nested) && canFollowParagraphDirectly(nested);
}

function listDelimiter(list: ProseMirrorNode, context: BlockContext): ListDelimiter {
  const candidates: readonly ListDelimiter[] = list.type.name === 'bulletList' ? BULLETS : ['.', ')'];
  // A repeated delimiter would merge two lists into one, or, beside a marker, draw a rule (`- - -`).
  const free = candidates.find((candidate) => candidate !== context.previousList && candidate !== context.besideMarker);
  if (!free) throw new Error('No list delimiter is free');
  return free;
}

const MAX_LIST_NUMBER = 999_999_999;

/** Markdown numbers a list from a whole number of at least 1; any other start is written as 1. */
function firstNumber(list: ProseMirrorNode): number {
  const start = list.attrs.start as number;
  return Number.isInteger(start) && start >= 1 ? start : 1;
}

function listToLines(list: ProseMirrorNode, listPos: number, context: BlockContext): { lines: string[]; delimiter: ListDelimiter } {
  const delimiter = listDelimiter(list, context);
  const ordered = list.type.name === 'orderedList';
  const itemPositions: number[] = [];
  list.forEach((_item, offset) => itemPositions.push(listPos + 1 + offset));
  const compact = itemPositions.every((pos, index) => isCompactItem(list.child(index), pos, context.notes));

  const items = itemPositions.map((itemPos, index) => {
    const marker = ordered ? `${Math.min(firstNumber(list) + index, MAX_LIST_NUMBER)}${delimiter} ` : `${delimiter} `;
    const content = blocksToLines(list.child(index), itemPos, context.notes, delimiter, compact);
    return content.length === 0 ? [marker.trimEnd()] : prefixed(content, marker, ' '.repeat(marker.length));
  });
  const lines = items.flatMap((item, index) => (index === 0 || compact ? item : ['', ...item]));
  return { lines, delimiter };
}

const DELIMITERS = { left: ':---', center: ':---:', right: '---:' };

/** A cell as the one line of inline Markdown it is, as a heading's text is, with each pipe kept in its cell. */
function cellLine(cell: ProseMirrorNode, pos: number, notes: ExportNotes): string {
  const [line = ''] = inlineToMarkdown(runsOf(cell, pos, notes), true);
  return line.replaceAll('|', '\\|');
}

/** A table: the header row, the delimiter row that holds the alignments, then each row. */
function tableToLines(table: ProseMirrorNode, pos: number, notes: ExportNotes): string[] {
  const row = (cells: readonly string[]) => `| ${cells.join(' | ')} |`;
  const delimiters = alignmentsOf(table).map((alignment) => (alignment ? DELIMITERS[alignment] : '---'));
  const written = table.children.map((tableRow, rowIndex) => row(tableRow.children.map((cell, column) => cellLine(cell, cellPosition({ table, pos }, rowIndex, column), notes))));
  return [...written.slice(0, 1), row(delimiters), ...written.slice(1)];
}

function commentLines(texts: readonly string[]): string[] {
  // `-->` would end the comment early.
  return texts.map((text) => `<!-- Comment: ${text.replace(/\s+/g, ' ').trim().replace(/--+>/g, (end) => `${end.slice(0, -1)}&gt;`)} -->`);
}

/** The lines of one block, or `null` when Markdown has nothing to write for it. */
function blockToLines(node: ProseMirrorNode, pos: number, context: BlockContext): string[] | null {
  switch (node.type.name) {
    case 'paragraph': {
      const lines = inlineToMarkdown(runsOf(node, pos, context.notes));
      return lines.length === 1 && lines[0] === '' ? null : lines;
    }
    case 'heading': {
      const [line = ''] = inlineToMarkdown(runsOf(node, pos, context.notes), true);
      return [`${'#'.repeat(node.attrs.level as number)}${line === '' ? '' : ` ${line}`}`];
    }
    case 'codeBlock':
      return fenced(node);
    case 'horizontalRule':
      // Beside a list marker `---` would read as a rule replacing the item (`- ---`).
      return [context.besideMarker ? '___' : '---'];
    case 'table':
      return tableToLines(node, pos, context.notes);
    case 'blockquote': {
      const content = blocksToLines(node, pos, context.notes, null, false);
      return content.length === 0 ? ['>'] : prefixed(content, '> ', '> ');
    }
    default:
      throw new Error(`No Markdown form for node type "${node.type.name}"`);
  }
}

/** The blocks inside `parent`, separated by blank lines unless `compact`. */
function blocksToLines(
  parent: ProseMirrorNode,
  parentPos: number,
  notes: ExportNotes,
  itemMarker: ListDelimiter | null,
  compact: boolean,
): string[] {
  const written: string[][] = [];
  let previousList: ListDelimiter | null = null;
  let pos = parentPos + 1;

  for (const child of parent.children) {
    const context: BlockContext = { notes, besideMarker: written.length === 0 ? itemMarker : null, previousList };
    if (isList(child)) {
      const list = listToLines(child, pos, context);
      written.push(list.lines);
      previousList = list.delimiter;
    } else {
      const lines = blockToLines(child, pos, context);
      const comments = notes.comments.get(pos);
      if (lines) written.push(lines);
      if (comments) written.push(commentLines(comments));
      // A block that writes nothing does not separate two lists.
      if (lines || comments) previousList = null;
    }
    pos += child.nodeSize;
  }
  return written.flatMap((lines, index) => (index === 0 || compact ? lines : ['', ...lines]));
}

export function documentToMarkdown(doc: DocumentJSON, options: MarkdownExportOptions = {}): string {
  const parsed = documentFromJSON(doc);
  const node = options.includeTodos === false ? withoutTodos(parsed) : parsed;
  const notes = collectNotes(node, options);
  const body = blocksToLines(node, -1, notes, null, false);
  const footnotes = notes.footnotes.map((text, index) => `[^${index + 1}]: ${textToMarkdown(text)}`);
  const lines = footnotes.length > 0 ? [...body, ...(body.length > 0 ? [''] : []), ...footnotes] : body;
  return lines.length === 0 ? '' : `${lines.join('\n')}\n`;
}

/** How many visible TODO markers the document holds: marker lines and bracketed markers (see `todos.ts`). */
export function countTodoMarkers(doc: DocumentJSON): number {
  return countTodos(documentFromJSON(doc));
}
