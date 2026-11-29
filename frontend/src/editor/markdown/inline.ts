/**
 * Inline content to Markdown.
 *
 * Text is first cut into pieces (characters, delimiters, code spans, line
 * breaks), then two passes make the result read back exactly:
 *
 * 1. Emphasis delimiters only work when the characters around them satisfy
 *    CommonMark's flanking rules. Where they would not (bold text ending in a
 *    space, or in punctuation followed by a letter), the neighbouring
 *    character is written as a numeric character reference, which counts as
 *    punctuation on both sides and decodes to the same character.
 * 2. Characters that would start Markdown syntax are backslash-escaped.
 *
 * Bold is always `**` and italic always `_`, so two delimiter runs of the
 * same kind never touch and the parser has only one way to pair them.
 */
import { commonmark } from './commonmark';

export interface InlineFormat {
  href: string | null;
  bold: boolean;
  italic: boolean;
  code: boolean;
}

export type InlineRun =
  | { kind: 'text'; text: string; format: InlineFormat; footnotes: readonly number[] }
  | { kind: 'break' };

type Piece =
  | { kind: 'char'; char: string; entity: boolean }
  | { kind: 'raw'; text: string }
  | { kind: 'delimiter'; text: '**' | '_'; side: 'open' | 'close' }
  | { kind: 'break' };

type CharClass = 'space' | 'punctuation' | 'word';

const { isWhiteSpace, isMdAsciiPunct, isPunctChar } = commonmark.utils;

function classOf(char: string): CharClass {
  const code = char.codePointAt(0) ?? 0x20;
  if (isWhiteSpace(code)) return 'space';
  return isMdAsciiPunct(code) || isPunctChar(char) ? 'punctuation' : 'word';
}

/** How the parser will see the edge of a piece that touches a delimiter. */
function edgeClass(piece: Piece | undefined): CharClass {
  if (!piece || piece.kind === 'break') return 'space';
  if (piece.kind === 'char' && !piece.entity) return classOf(piece.char);
  return 'punctuation';
}

type MarkLayer = { kind: 'link'; href: string } | { kind: 'bold' } | { kind: 'italic' };

function layersOf(format: InlineFormat): MarkLayer[] {
  const layers: MarkLayer[] = [];
  if (format.href !== null) layers.push({ kind: 'link', href: format.href });
  if (format.bold) layers.push({ kind: 'bold' });
  if (format.italic) layers.push({ kind: 'italic' });
  return layers;
}

function sameLayer(a: MarkLayer | undefined, b: MarkLayer | undefined): boolean {
  if (!a || !b || a.kind !== b.kind) return false;
  return a.kind !== 'link' || a.href === (b as typeof a).href;
}

function destination(href: string): string {
  return href.replace(/[\\()<>&]/g, '\\$&');
}

function opening(layer: MarkLayer): Piece {
  if (layer.kind === 'link') return { kind: 'raw', text: '[' };
  return { kind: 'delimiter', text: layer.kind === 'bold' ? '**' : '_', side: 'open' };
}

function closing(layer: MarkLayer): Piece {
  if (layer.kind === 'link') return { kind: 'raw', text: `](${destination(layer.href)})` };
  return { kind: 'delimiter', text: layer.kind === 'bold' ? '**' : '_', side: 'close' };
}

function codeSpan(text: string): string {
  const longestRun = Math.max(0, ...(text.match(/`+/g) ?? []).map((run) => run.length));
  const fence = '`'.repeat(longestRun + 1);
  // The parser strips one space from each end when both are there, and a
  // backtick at an edge would join the fence.
  const strippable = text.startsWith(' ') && text.endsWith(' ') && /[^ ]/.test(text);
  const padding = strippable || text.startsWith('`') || text.endsWith('`') ? ' ' : '';
  return `${fence}${padding}${text}${padding}${fence}`;
}

function toPieces(runs: readonly InlineRun[]): Piece[] {
  const pieces: Piece[] = [];
  let open: MarkLayer[] = [];
  const reshape = (wanted: MarkLayer[]) => {
    let shared = 0;
    while (shared < open.length && sameLayer(open[shared], wanted[shared])) shared += 1;
    for (const layer of open.slice(shared).reverse()) pieces.push(closing(layer));
    for (const layer of wanted.slice(shared)) pieces.push(opening(layer));
    open = wanted;
  };

  for (const run of runs) {
    if (run.kind === 'break') {
      reshape([]);
      pieces.push({ kind: 'break' });
      continue;
    }
    reshape(layersOf(run.format));
    if (run.format.code) pieces.push({ kind: 'raw', text: codeSpan(run.text) });
    else for (const char of run.text) pieces.push({ kind: 'char', char, entity: false });
    for (const number of run.footnotes) pieces.push({ kind: 'raw', text: `[^${number}]` });
  }
  reshape([]);
  return pieces;
}

function isChar(piece: Piece | undefined): piece is Extract<Piece, { kind: 'char' }> {
  return piece?.kind === 'char';
}

/** Whitespace the parser would trim or reinterpret is written as a character reference. */
function protectWhitespace(pieces: readonly Piece[]): void {
  pieces.forEach((piece, index) => {
    if (!isChar(piece) || !/\s/.test(piece.char)) return;
    const atLineStart = index === 0 || pieces[index - 1]?.kind === 'break';
    const atLineEnd = index === pieces.length - 1 || pieces[index + 1]?.kind === 'break';
    if (piece.char !== ' ' || atLineStart || atLineEnd) piece.entity = true;
  });
}

function encode(piece: Piece | undefined): boolean {
  if (!isChar(piece) || piece.entity) return false;
  piece.entity = true;
  return true;
}

/**
 * Makes every delimiter able to do its job, by turning neighbouring
 * characters into references until the flanking rules hold. Each round only
 * adds references, so it ends.
 */
function satisfyFlanking(pieces: readonly Piece[]): void {
  let changed = true;
  while (changed) {
    changed = false;
    pieces.forEach((piece, index) => {
      if (piece.kind !== 'delimiter') return;
      const [inner, outer] =
        piece.side === 'open' ? [pieces[index + 1], pieces[index - 1]] : [pieces[index - 1], pieces[index + 1]];
      if (edgeClass(inner) === 'space') changed = encode(inner) || changed;
      // `_` never works against a word character; `**` only fails there when its content edge is punctuation.
      const outerMayBeWord = piece.text === '**' && edgeClass(inner) === 'word';
      if (!outerMayBeWord && edgeClass(outer) === 'word') changed = encode(outer) || changed;
    });
  }
}

const ALWAYS_ESCAPED = new Set(['\\', '`', '*', '[', ']', '<']);
const CHARACTER_REFERENCE = /^(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});/;

function isPlainChar(piece: Piece | undefined): piece is Extract<Piece, { kind: 'char' }> {
  return isChar(piece) && !piece.entity;
}

/** The literal characters following `from`, up to the next piece that is not one. */
function plainTextFrom(line: readonly Piece[], from: number): { text: string; reachesEnd: boolean } {
  let text = '';
  let index = from;
  for (let piece = line[index]; isPlainChar(piece); piece = line[index]) {
    text += piece.char;
    index += 1;
  }
  return { text, reachesEnd: index === line.length };
}

/**
 * The index of the character at the start of a line that would turn the line
 * into a block (heading, quote, list item, rule, fence, setext underline).
 */
function blockMarkerIndex(line: readonly Piece[]): number | null {
  const { text, reachesEnd } = plainTextFrom(line, 0);
  // Stands for "something that is not a space follows".
  const probe = reachesEnd ? text : `${text}\u0001`;
  if (/^(?:#{1,6}(?: |$)|>|[-+](?: |$)|-[- ]*$|=+$|~~~)/.test(probe)) return 0;
  const ordered = /^(\d{1,9})[.)](?: |$)/.exec(probe);
  return ordered?.[1] ? ordered[1].length : null;
}

const TODO_OPENING = '[TODO:';

/**
 * The indices of the two brackets of each `[TODO: …]` that can be written as they are. A draft writes one where a fact
 * is missing, and a pair of brackets is plain text unless a link or reference follows it, so it is left readable when
 * nothing in or around it could be taken for one: no other bracket inside, no `(`, `[` or `:` after it, no `!` before
 * it, no formatting inside it, and not inside the text of a link.
 */
function bareMarkerBrackets(line: readonly Piece[]): Set<number> {
  const bare = new Set<number>();
  let inLink = false;
  line.forEach((piece, index) => {
    if (piece.kind === 'raw') inLink = piece.text === '[' || (inLink && !piece.text.startsWith(']('));
    if (inLink || !isPlainChar(piece) || piece.char !== '[') return;
    const opening = line.slice(index, index + TODO_OPENING.length);
    if (!opening.every((each, offset) => isPlainChar(each) && each.char === TODO_OPENING[offset])) return;
    if (isPlainChar(line[index - 1]) && (line[index - 1] as Extract<Piece, { kind: 'char' }>).char === '!') return;

    let end = index + TODO_OPENING.length;
    while (isPlainChar(line[end]) && !'[]'.includes((line[end] as Extract<Piece, { kind: 'char' }>).char)) end += 1;
    const closing = line[end];
    const after = line[end + 1];
    if (!isPlainChar(closing) || closing.char !== ']') return;
    if (after !== undefined && (after.kind !== 'char' || (isPlainChar(after) && '([:'.includes(after.char)))) return;
    bare.add(index).add(end);
  });
  return bare;
}

function reference(char: string): string {
  return `&#x${(char.codePointAt(0) ?? 0).toString(16).toUpperCase()};`;
}

function renderLine(line: readonly Piece[], heading: boolean): string {
  const marker = heading ? null : blockMarkerIndex(line);
  const bare = heading ? new Set<number>() : bareMarkerBrackets(line);
  return line
    .map((piece, index) => {
      if (piece.kind !== 'char') return piece.kind === 'break' ? '' : piece.text;
      if (piece.entity) return reference(piece.char);
      const { char } = piece;
      const previous = line[index - 1];
      const next = line[index + 1];
      const special =
        index === marker ||
        ALWAYS_ESCAPED.has(char) ||
        (char === '_' && !(isPlainChar(previous) && classOf(previous.char) === 'word' && isPlainChar(next) && classOf(next.char) === 'word')) ||
        (char === '&' && CHARACTER_REFERENCE.test(plainTextFrom(line, index + 1).text)) ||
        // `![` would start an image.
        (char === '!' && next?.kind === 'raw' && next.text.startsWith('[')) ||
        // After a footnote reference these would complete a link or a definition.
        ((char === '(' || char === ':') && previous?.kind === 'raw' && previous.text.endsWith(']')) ||
        // A closing run of `#` is dropped from a heading.
        (heading && char === '#' && index === line.length - 1);
      return special && !bare.has(index) ? `\\${char}` : char;
    })
    .join('');
}

function splitLines(pieces: readonly Piece[]): Piece[][] {
  const lines: Piece[][] = [[]];
  for (const piece of pieces) {
    if (piece.kind === 'break') lines.push([]);
    else lines[lines.length - 1]?.push(piece);
  }
  return lines;
}

/** A line break that ends the block shows nothing and has no Markdown form. */
function withoutTrailingBreaks(runs: readonly InlineRun[]): readonly InlineRun[] {
  let end = runs.length;
  while (runs[end - 1]?.kind === 'break') end -= 1;
  return runs.slice(0, end);
}

/** A heading is one line, so each line end in it is written as a space, and one at either end is not written. */
function onOneLine(runs: readonly InlineRun[]): readonly InlineRun[] {
  const joined: InlineRun[] = [];
  let lineEnd = false;
  for (const run of runs) {
    if (run.kind === 'break') {
      lineEnd = joined.length > 0;
      continue;
    }
    if (lineEnd) joined.push({ kind: 'text', text: ' ', format: PLAIN, footnotes: [] });
    lineEnd = false;
    joined.push(run);
  }
  return joined;
}

/** The lines of one paragraph or heading. Every line but the last ends in a hard break. */
export function inlineToMarkdown(runs: readonly InlineRun[], heading = false): string[] {
  const pieces = toPieces(heading ? onOneLine(runs) : withoutTrailingBreaks(runs));
  protectWhitespace(pieces);
  satisfyFlanking(pieces);
  const lines = splitLines(pieces);
  return lines.map((line, index) => renderLine(line, heading) + (index < lines.length - 1 ? '\\' : ''));
}

const PLAIN: InlineFormat = { href: null, bold: false, italic: false, code: false };

/** Plain text as one line of Markdown that reads back as that text. */
export function textToMarkdown(text: string): string {
  const line = text.replace(/\s+/g, ' ').trim();
  return inlineToMarkdown([{ kind: 'text', text: line, format: PLAIN, footnotes: [] }]).join('');
}
