/** Comments, proposed edits and the list the backend answers with, as the tests share them. */
import type { CommentList, CommentOut, EditTarget, LastEditRun, EditProposalOut } from '@/api/comments';

import type { FakeRevisionServer } from './revision';

const MOMENT = '2026-03-01T10:00:00Z';

export function comment(overrides: Partial<CommentOut> = {}): CommentOut {
  return {
    id: 'm-1',
    body: 'Lead with what went wrong.',
    quote: 'We moved the retrieval suite to the new index.',
    scope: 'selection',
    status: 'pending',
    error: null,
    created_at: MOMENT,
    updated_at: MOMENT,
    ...overrides,
  };
}

/** A note on the whole article: a comment with no quote and no place in the text. */
export const note = (overrides: Partial<CommentOut> = {}): CommentOut =>
  comment({ id: 'n-1', body: 'Lead with the failure, not the setup.', quote: '', scope: 'article', ...overrides });

export const rangeTarget = (overrides: Partial<Extract<EditTarget, { kind: 'range' }>> = {}): EditTarget => ({
  kind: 'range',
  block_id: 'intro',
  start: 0,
  end: 19,
  quote: 'We moved the suite.',
  code: false,
  ...overrides,
});

export const blocksTarget = (overrides: Partial<Extract<EditTarget, { kind: 'blocks' }>> = {}): EditTarget => ({
  kind: 'blocks',
  block_ids: ['a', 'b'],
  quote: 'First.\n\nSecond.',
  in_place: false,
  ...overrides,
});

export function proposal(overrides: Partial<EditProposalOut> = {}): EditProposalOut {
  return {
    id: 'x-1',
    job_id: 'job-edit-1',
    comment_ids: ['m-1'],
    in_scope: true,
    target: rangeTarget(),
    original: 'We moved the suite.',
    replacement: 'The new index failed four tests.',
    note: null,
    unverified_figures: [],
    revision_ordinal: 3,
    status: 'pending',
    created_at: MOMENT,
    decided_at: null,
    ...overrides,
  };
}

export const lastRun = (overrides: Partial<LastEditRun> = {}): LastEditRun => ({
  job_id: 'job-edit-1',
  status: 'succeeded',
  finished_at: MOMENT,
  proposed: 1,
  failed: 0,
  skipped: 0,
  stale: 0,
  error: null,
  ...overrides,
});

export function commentList(comments: CommentOut[] = [], proposals: EditProposalOut[] = [], run: Partial<CommentList['run']> = {}): CommentList {
  return { comments, proposals, run: { running_job_id: null, last: null, ...run } };
}

/** A frame of an edit job's stream, as the backend sends it: the fields are under `payload`. */
export const editProgress = (done: number, total: number) => ({ event: 'edits.progress', data: { payload: { done, total } } });

export const editsProposed = (proposalIds: string[], commentIds: string[]) => ({
  event: 'edits.proposed',
  data: { payload: { proposal_ids: proposalIds, comment_ids: commentIds } },
});

export const editsDone = (overrides: Record<string, number> = {}) => ({
  event: 'edits.done',
  data: { payload: { proposed: 1, failed: 0, skipped: 0, stale: 0, ...overrides } },
});

export const STALE_SENTENCE = 'The text changed while this edit was being written. Fix it again on the current text.';

/**
 * The server's side of comments and decisions, as the contract describes it,
 * so a test can press Accept and see the list change the way the real one does.
 */
export class FakeCommentServer {
  /** The revision that answers the notes, which a changed or removed note sends back to pending. */
  revision: FakeRevisionServer | null = null;

  constructor(public list: CommentList) {}

  /** What the server does with `PUT /comments/{id}`: makes the comment or rewords it. Answers the status and the comment. */
  save(id: string, request: { body: string; quote?: string; scope?: CommentOut['scope'] }): { status: 200 | 201; comment: CommentOut } {
    const scope = request.scope ?? 'selection';
    const existing = this.list.comments.find((each) => each.id === id);
    if (existing) {
      if (existing.body !== request.body) {
        Object.assign(existing, { body: request.body, status: 'pending', error: null, updated_at: new Date().toISOString() });
        this.revision?.noteChanged(id);
      }
      return { status: 200, comment: structuredClone(existing) };
    }
    const made = comment({ id, body: request.body, quote: request.quote ?? '', scope, created_at: new Date(Date.now() + this.list.comments.length * 1000).toISOString() });
    this.list.comments.push(made);
    return { status: 201, comment: structuredClone(made) };
  }

  remove(id: string): void {
    this.list.comments = this.list.comments.filter((each) => each.id !== id);
    this.revision?.noteChanged(id);
  }

  /** What the server answers a batch of decisions with; it refuses nothing. */
  decide(decisions: { proposal_id: string; decision: string }[]): CommentList {
    for (const { proposal_id: id, decision } of decisions) {
      const proposal = this.list.proposals.find((each) => each.id === id);
      if (!proposal) continue;
      if (decision === 'accepted') {
        proposal.status = 'accepted';
        if (proposal.in_scope) this.setComments(proposal, { status: 'applied', error: null });
      } else if (decision === 'rejected') {
        this.list.proposals = this.list.proposals.filter((each) => each.id !== id);
        this.setComments(proposal, { status: 'pending' });
      } else if (decision === 'undone') {
        proposal.status = 'pending';
        if (proposal.in_scope) this.setComments(proposal, { status: 'proposed' });
      } else if (decision === 'stale') {
        proposal.status = 'stale';
        this.setComments(proposal, { status: 'pending', error: STALE_SENTENCE });
      }
    }
    return structuredClone(this.list);
  }

  private setComments(proposal: EditProposalOut, change: Partial<CommentOut>) {
    for (const each of this.list.comments) if (proposal.comment_ids.includes(each.id)) Object.assign(each, change);
  }

  /** Adds an edit the model proposed, and marks its comments as answered. */
  propose(...proposals: EditProposalOut[]): void {
    for (const proposal of proposals) {
      this.list.proposals.push(proposal);
      if (proposal.in_scope) this.setComments(proposal, { status: 'proposed', error: null });
    }
  }
}
