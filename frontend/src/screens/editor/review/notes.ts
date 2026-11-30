/** The notes of a review as the panel shows them: in words, and in the places they point at. */
import type { Review, ReviewNote, ReviewNoteKind, ReviewVerdict } from '@/api/review';
import type { Anchor } from '@/editor';

import { COMMENT_LIMIT } from '../comments/CommentComposer';

export const VERDICT_SENTENCE: Record<ReviewVerdict, string> = {
  ready: 'Ready to publish.',
  nearly_ready: 'Nearly ready: a few things to settle first.',
  not_ready: 'Not ready yet.',
};

export const KIND_LABEL: Record<ReviewNoteKind, string> = {
  structure: 'Structure',
  clarity: 'Clarity',
  accuracy: 'Accuracy',
  language: 'Language',
  style: 'Style',
  missing: 'Missing',
  cut: 'Cut',
};

/** Where in the article a note about a passage points, or `null` for a note about the whole article. */
export function anchorOf(note: ReviewNote): Anchor | null {
  const { target } = note;
  if (note.scope !== 'selection' || target === null) return null;
  return { blockId: target.block_id, start: target.start, end: target.end, quote: target.quote };
}

export const openNotes = (review: Review): ReviewNote[] => review.notes.filter(({ status }) => status === 'open');

/**
 * A review made before notes were weighed: its notes all read as optional, and its verdict still asks for something to be
 * settled. It is shown as it was, in one group, rather than as a verdict that contradicts a list of optional notes.
 */
export const isUnweighed = (review: Review): boolean => review.verdict !== 'ready' && !review.notes.some(({ weight }) => weight === 'must');

/** The open notes that publication should wait for, and the open ones it need not, each in the order the editor gave them. */
export const toSettle = (open: readonly ReviewNote[]): ReviewNote[] => open.filter(({ weight }) => weight === 'must');
export const optional = (open: readonly ReviewNote[]): ReviewNote[] => open.filter(({ weight }) => weight === 'could');
export const decidedNotes = (review: Review): ReviewNote[] => review.notes.filter(({ status }) => status !== 'open');

/** "3 accepted, 2 discarded": what the writer has decided, in the words of the line that opens the decided notes. */
export function decidedSummary(decided: readonly ReviewNote[]): string {
  const accepted = decided.filter(({ status }) => status === 'accepted').length;
  const parts = [accepted > 0 ? `${accepted} accepted` : '', decided.length - accepted > 0 ? `${decided.length - accepted} discarded` : ''];
  return parts.filter(Boolean).join(', ');
}

/** What accepting all said it did: how many became comments, and how many passages were not in the article any more. */
export function acceptedSummary(accepted: number, unplaced: number): string {
  const made = accepted === 0 ? '' : `${accepted} ${accepted === 1 ? 'note' : 'notes'} accepted as ${accepted === 1 ? 'a comment' : 'comments'}.`;
  const left =
    unplaced === 0
      ? ''
      : `${unplaced} could not be placed: ${unplaced === 1 ? 'its passage is' : 'their passages are'} not in the article any more. Keep ${unplaced === 1 ? 'it' : 'them'} as ${unplaced === 1 ? 'a note' : 'notes'} on the whole article, or discard ${unplaced === 1 ? 'it' : 'them'}.`;
  return [made, left].filter(Boolean).join(' ');
}

/** The most characters of a quote that a note on the whole article keeps in its words, as the server keeps them. */
const CONTEXT_LIMIT = 200;
/**
 * The words of a note for the whole article, beginning with the passage it was about, as the server begins the
 * note of a passage it cannot find: the passage on one line and cut at 200 characters, if the words with it still
 * fit a comment, and the words alone if not.
 */
export function withContext(quote: string, body: string): string {
  const passage = Array.from(quote.split(/\s+/).filter(Boolean).join(' '));
  const shown = passage.length > CONTEXT_LIMIT ? `${passage.slice(0, CONTEXT_LIMIT - 1).join('')}…` : passage.join('');
  const words = `About "${shown}": ${body}`;
  return Array.from(words).length <= COMMENT_LIMIT ? words : body;
}
