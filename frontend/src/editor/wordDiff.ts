/**
 * Which words of a text stay, go or come in when it is rewritten.
 *
 * Words carry the whitespace after them, as the server's version comparison does, so the pieces put
 * back together read as the text they came from.
 */

export type WordOp = 'equal' | 'delete' | 'insert';

export interface WordSegment {
  op: WordOp;
  text: string;
}

/** Past this many table cells the two texts are compared as wholes: a paragraph this long is rewritten anyway. */
const MAX_CELLS = 250_000;

const WORD = /\S+\s*|\s+/g;

const words = (text: string): string[] => text.match(WORD) ?? [];

function push(segments: WordSegment[], op: WordOp, text: string): void {
  const last = segments[segments.length - 1];
  if (last?.op === op) last.text += text;
  else segments.push({ op, text });
}

/** The table of common-subsequence lengths of `a[i..]` and `b[j..]`, row by row. */
function lengths(a: readonly string[], b: readonly string[]): Uint32Array {
  const width = b.length + 1;
  const table = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      const here = i * width + j;
      table[here] = a[i] === b[j] ? (table[here + width + 1] ?? 0) + 1 : Math.max(table[here + width] ?? 0, table[here + 1] ?? 0);
    }
  }
  return table;
}

/** What turns `before` into `after`, word by word. Equal texts are one `equal` segment; no text at all is no segment. */
export function diffWords(before: string, after: string): WordSegment[] {
  if (before === after) return before === '' ? [] : [{ op: 'equal', text: before }];
  const a = words(before);
  const b = words(after);
  if ((a.length + 1) * (b.length + 1) > MAX_CELLS) {
    return [...(before === '' ? [] : [{ op: 'delete' as const, text: before }]), ...(after === '' ? [] : [{ op: 'insert' as const, text: after }])];
  }

  const table = lengths(a, b);
  const width = b.length + 1;
  const segments: WordSegment[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      push(segments, 'equal', a[i] ?? '');
      i += 1;
      j += 1;
    } else if ((table[(i + 1) * width + j] ?? 0) >= (table[i * width + j + 1] ?? 0)) {
      push(segments, 'delete', a[i] ?? '');
      i += 1;
    } else {
      push(segments, 'insert', b[j] ?? '');
      j += 1;
    }
  }
  for (; i < a.length; i += 1) push(segments, 'delete', a[i] ?? '');
  for (; j < b.length; j += 1) push(segments, 'insert', b[j] ?? '');
  return segments;
}
