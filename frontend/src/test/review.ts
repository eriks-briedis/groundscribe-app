/** The editorial review as the backend answers with it, and a fake of the server's side of it. */
import type { Review, ReviewNote, ReviewState } from '@/api/review';

const MOMENT = '2026-03-01T10:00:00Z';

export const reviewNote = (overrides: Partial<ReviewNote> = {}): ReviewNote => ({
  id: 'v-1',
  kind: 'clarity',
  weight: 'must',
  body: 'Say who this is for before the first figure.',
  scope: 'selection',
  quote: 'We moved the suite.',
  target: { kind: 'range', block_id: 'intro', start: 0, end: 19, quote: 'We moved the suite.', code: false },
  status: 'open',
  comment_id: null,
  ...overrides,
});

/** A note about the whole article: no quote and no place in the text. */
export const articleNote = (overrides: Partial<ReviewNote> = {}): ReviewNote =>
  reviewNote({ id: 'v-9', kind: 'structure', body: 'Open with what went wrong, not with the setup.', scope: 'article', quote: '', target: null, ...overrides });

export const review = (overrides: Partial<Review> = {}): Review => ({
  id: 'review-1',
  round: 1,
  verdict: 'nearly_ready',
  summary: 'The article makes its point, but it opens with the setup.',
  brief: null,
  revision_ordinal: 3,
  current_revision_ordinal: 3,
  created_at: MOMENT,
  notes: [reviewNote(), reviewNote({ id: 'v-2', kind: 'language', body: 'Cut the repeated word.', quote: 'The old index passed 8 of 10.', target: { kind: 'range', block_id: 'next', start: 0, end: 29, quote: 'The old index passed 8 of 10.', code: false } }), articleNote()],
  ...overrides,
});

export const reviewState = (overrides: Partial<ReviewState> = {}): ReviewState => ({ brief: null, running: null, review: null, ...overrides });

/** A frame of a review job's stream, as the backend sends it: the fields are under `payload`. */
export const reviewDone = (overrides: Record<string, unknown> = {}) => ({
  event: 'review.done',
  data: { payload: { verdict: 'nearly_ready', notes: 3, unplaced: 0, ...overrides } },
});

/**
 * The server's side of the review: what a decision does to a note, as the contract describes it, so that a test can
 * accept, discard and undo and see the state change the way the real one does.
 */
export class FakeReviewServer {
  constructor(public state: ReviewState = reviewState()) {}

  /** What `POST /review/notes/{id}/decision` answers with: the note, or the refusal. */
  decide(noteId: string, request: { decision: string; comment_id?: string | null }): { status: 200; note: ReviewNote } | { status: number; detail: string } {
    const note = this.state.review?.notes.find((each) => each.id === noteId);
    if (!note) return { status: 404, detail: 'That note was not found.' };
    if (request.decision === 'reopened') {
      if (note.status === 'open') return { status: 409, detail: 'Only a note that was decided can be reopened.' };
      Object.assign(note, { status: 'open', comment_id: null });
    } else {
      if (note.status !== 'open') return { status: 409, detail: 'This note has been decided already.' };
      Object.assign(note, { status: request.decision, comment_id: request.decision === 'accepted' ? (request.comment_id ?? null) : null });
    }
    return { status: 200, note: structuredClone(note) };
  }
}
