/** Revisions of the whole article, as the backend answers with them, and a fake of the server's side of them. */
import type { CommentList } from '@/api/comments';
import type { LastRevision, RevisionState, WaitingRevision } from '@/api/revision';

import type { FakeCommentServer } from './comments';

const MOMENT = '2026-03-01T10:00:00Z';

export const REVISED_MARKDOWN = 'We moved the retrieval suite to the new index.\n\nThe old index passed 8 of 10.\n';

export function waitingRevision(overrides: Partial<WaitingRevision> = {}): WaitingRevision {
  return {
    job_id: 'job-rev-1',
    comment_ids: ['n-1'],
    markdown: REVISED_MARKDOWN,
    words: 17,
    note: 'Cut the setup and led with the result.',
    unverified_figures: [],
    revision_ordinal: 3,
    sources_used: 1,
    sources_cut: false,
    finished_at: MOMENT,
    ...overrides,
  };
}

export const lastRevision = (overrides: Partial<LastRevision> = {}): LastRevision => ({ job_id: 'job-rev-1', status: 'succeeded', finished_at: MOMENT, error: null, ...overrides });

export const NO_REVISION: RevisionState = { running_job_id: null, waiting: null, last: null };

export const revisionState = (overrides: Partial<RevisionState> = {}): RevisionState => ({ ...NO_REVISION, ...overrides });

/** A frame of a revision job's stream, as the backend sends it: the fields are under `payload`. */
export const revisionDelta = (text: string) => ({ event: 'revision.delta', data: { payload: { text } } });

export const revisionDone = (overrides: Record<string, unknown> = {}) => ({
  event: 'revision.done',
  data: { payload: { words: 17, sources_used: 1, sources_cut: false, ...overrides } },
});

/**
 * The server's side of revising: what a decision does to the notes and to what waits, as the contract describes it,
 * so a test can use or discard a revision and see the list change the way the real one does.
 */
export class FakeRevisionServer {
  /** Answers a decision with this status instead of working, for the test of a failed one. */
  failNextDecision: { status: number; detail: string } | null = null;

  constructor(
    private readonly comments: FakeCommentServer,
    public state: RevisionState = NO_REVISION,
  ) {
    comments.revision = this;
  }

  /** A revision was written for these notes and waits for the writer. */
  finish(waiting: WaitingRevision = waitingRevision()): void {
    this.state = { running_job_id: null, waiting, last: lastRevision({ job_id: waiting.job_id }) };
    for (const each of this.comments.list.comments) if (waiting.comment_ids.includes(each.id)) each.status = 'proposed';
  }

  /** What `POST /revision/decision` answers with, or the refusal. */
  decide(jobId: string, decision: 'accepted' | 'discarded'): { status: 200; list: CommentList } | { status: number; detail: string } {
    if (this.failNextDecision) {
      const failure = this.failNextDecision;
      this.failNextDecision = null;
      return failure;
    }
    const { waiting } = this.state;
    if (waiting === null || waiting.job_id !== jobId) return { status: 409, detail: 'That revision is no longer waiting.' };
    for (const each of this.comments.list.comments) if (waiting.comment_ids.includes(each.id)) each.status = decision === 'accepted' ? 'applied' : 'pending';
    this.state = { ...this.state, waiting: null };
    return { status: 200, list: structuredClone(this.comments.list) };
  }

  /** A note was reworded or removed: the revision that answered it no longer stands. */
  noteChanged(commentId: string): void {
    const { waiting } = this.state;
    if (waiting === null || !waiting.comment_ids.includes(commentId)) return;
    for (const each of this.comments.list.comments) if (waiting.comment_ids.includes(each.id)) each.status = 'pending';
    this.state = { ...this.state, waiting: null };
  }
}
