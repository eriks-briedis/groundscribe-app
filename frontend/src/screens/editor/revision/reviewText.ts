/** The sentences the review of a revision is made of. */
import type { AlignmentCounts } from '@/editor';

export const CHANGED_SINCE =
  'You have changed the article since this revision was written. Using it replaces those changes in the paragraphs it rewrote.';

const COUNTED: readonly [keyof AlignmentCounts, string][] = [
  ['rewritten', 'rewritten'],
  ['added', 'added'],
  ['removed', 'removed'],
  ['moved', 'moved'],
  ['unchanged', 'unchanged'],
];

/** How many blocks change and how many stay: "2 paragraphs rewritten, 1 added, 3 moved, 4 unchanged." */
export function countsSentence(counts: AlignmentCounts): string {
  const parts = COUNTED.filter(([key]) => counts[key] > 0).map(([key, word], index) => {
    const number = counts[key];
    const noun = index === 0 ? ` ${number === 1 ? 'paragraph' : 'paragraphs'}` : '';
    return `${number}${noun} ${word}`;
  });
  return parts.length === 0 ? 'The revision reads the same as your article.' : `${parts.join(', ')}.`;
}

/** The comments whose text the revision rewrites, which go with it. `null` when there are none. */
export function removedCommentsSentence(count: number): string | null {
  if (count === 0) return null;
  return count === 1
    ? '1 comment is on a paragraph this revision rewrites and will be removed.'
    : `${count} comments are on paragraphs this revision rewrites and will be removed.`;
}

export const figuresSentence = (figures: readonly string[]) =>
  `Contains figures that are in neither your article, your notes nor your sources: ${figures.join(', ')}.`;

export interface TextPiece {
  code: boolean;
  text: string;
}

/** The model's words, with what it put between backticks marked as code, and the backticks themselves left out. */
export function withCodeSpans(text: string): TextPiece[] {
  return text
    .split(/`([^`]+)`/)
    .map((piece, index) => ({ code: index % 2 === 1, text: piece }))
    .filter(({ text: piece }) => piece !== '');
}
