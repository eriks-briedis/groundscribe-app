/** What the comments and proposals the server lists mean for the panel: one card each, and who answers whom. */
import type { CommentList, CommentOut, EditProposalOut } from '@/api/comments';

export type CardKind =
  /** Waiting to be fixed. */
  | 'pending'
  /** The last attempt could not answer it. */
  | 'failed'
  /** An edit waits for the writer's decision. */
  | 'proposed'
  /** The edit's text is not where it was written for, so the article cannot take it as it is. It is on offer again when the text is. */
  | 'unplaced'
  /** The server decided the edit could not be placed: the text changed. */
  | 'stale'
  /** The article was changed, and the server could not be told. */
  | 'unsent'
  /** The edit is in the article. */
  | 'applied'
  /** The commented text is in a table, which models never change: it is the writer's to change. */
  | 'by-hand';

/**
 * What the server says of a comment whose text is in a table. It is no failure, and trying again would say it again.
 * The sentence is the server's (`IN_A_TABLE` in `backend/src/groundscribe/editing/errors.py`): change both together.
 */
export const IN_A_TABLE = 'The commented text is in a table, which the model does not change. Change the table by hand.';

export interface CommentCard {
  comment: CommentOut;
  number: number;
  kind: CardKind;
  /** The edit that answers this comment within its selection, if one is on offer or applied. */
  proposal: EditProposalOut | null;
  /** Whether the comment's text is still marked in the article. */
  marked: boolean;
  /** For an `unsent` card, why the server could not be told. */
  problem: string | null;
}

/** What the writer's article says about the proposals that the list does not. */
export interface ProposalView {
  /** Edits whose text is not in the article as it is now. */
  unplaced: ReadonlySet<string>;
  /** Proposals whose decision could not be sent, with the reason. The article already holds what they decided. */
  unsent: ReadonlyMap<string, string>;
}

export const NOTHING_SPECIAL: ProposalView = { unplaced: new Set(), unsent: new Map() };

/** The comments on passages of the article, which are the ones with a mark in it. */
export const selectionComments = (comments: readonly CommentOut[]): CommentOut[] => comments.filter(({ scope }) => scope === 'selection');

/** The notes on the whole article, which have no place in its text, oldest first. */
export const notesOf = (comments: readonly CommentOut[]): CommentOut[] =>
  comments.filter(({ scope }) => scope === 'article').sort((a, b) => a.created_at.localeCompare(b.created_at));

/** The number of each comment on a passage: those marked in the article in reading order, then any whose mark is not there. */
export function numberComments(comments: readonly CommentOut[], order: readonly string[]): Map<string, number> {
  const passages = selectionComments(comments);
  const listed = new Set(passages.map((comment) => comment.id));
  const ids = [...order.filter((id) => listed.has(id)), ...passages.map(({ id }) => id).filter((id) => !order.includes(id))];
  return new Map(ids.map((id, index) => [id, index + 1]));
}

const answering = (proposals: readonly EditProposalOut[], commentId: string, status: EditProposalOut['status']) =>
  proposals.find((proposal) => proposal.in_scope && proposal.status === status && proposal.comment_ids.includes(commentId)) ?? null;

function kindOf(comment: CommentOut, proposals: readonly EditProposalOut[], view: ProposalView): { kind: CardKind; proposal: EditProposalOut | null; problem: string | null } {
  const unsent = proposals.find((proposal) => proposal.in_scope && proposal.comment_ids.includes(comment.id) && view.unsent.has(proposal.id));
  if (unsent) return { kind: 'unsent', proposal: unsent, problem: view.unsent.get(unsent.id) ?? null };
  const pending = answering(proposals, comment.id, 'pending');
  if (pending) return { kind: view.unplaced.has(pending.id) ? 'unplaced' : 'proposed', proposal: pending, problem: null };
  // An applied comment is done, whatever an older attempt at it left behind.
  if (comment.status === 'applied') return { kind: 'applied', proposal: answering(proposals, comment.id, 'accepted'), problem: null };
  const stale = answering(proposals, comment.id, 'stale');
  if (stale) return { kind: 'stale', proposal: stale, problem: null };
  if (comment.error === IN_A_TABLE) return { kind: 'by-hand', proposal: null, problem: null };
  return { kind: comment.error === null ? 'pending' : 'failed', proposal: null, problem: null };
}

/** The cards in reading order. */
export function buildCards(list: CommentList, order: readonly string[], view: ProposalView = NOTHING_SPECIAL): CommentCard[] {
  const numbers = numberComments(list.comments, order);
  return selectionComments(list.comments)
    .map((comment) => ({ comment, number: numbers.get(comment.id) ?? 0, marked: order.includes(comment.id), ...kindOf(comment, list.proposals, view) }))
    .sort((a, b) => a.number - b.number);
}

/** The edits within the writer's selections that wait for a decision. */
export const proposalsToReview = (list: CommentList): EditProposalOut[] => list.proposals.filter((proposal) => proposal.in_scope && proposal.status === 'pending');

/** What the model suggested outside every selection, which is only ever applied one by one. */
export const outsideSuggestions = (list: CommentList): EditProposalOut[] =>
  list.proposals.filter((proposal) => !proposal.in_scope && (proposal.status === 'pending' || proposal.status === 'stale'));

/** The edits of the latest run that are in the article, and so can be taken back as a batch. */
export function appliedInLastRun(list: CommentList, order: readonly string[]): EditProposalOut[] {
  const lastJob = list.run.last?.job_id;
  return list.proposals.filter(
    (proposal) => proposal.in_scope && proposal.status === 'accepted' && proposal.job_id === lastJob && proposal.comment_ids.some((id) => order.includes(id)),
  );
}
