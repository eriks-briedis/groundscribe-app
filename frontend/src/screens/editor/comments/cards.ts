/** What the comments and proposals the server lists mean for the panel: one card each, and who answers whom. */
import type { CommentList, CommentOut, EditProposalOut } from '@/api/comments';

export type CardKind =
  /** Waiting to be fixed. */
  | 'pending'
  /** The last attempt could not answer it. */
  | 'failed'
  /** An edit waits for the writer's decision. */
  | 'proposed'
  /** The edit could not be placed: the text changed. */
  | 'stale'
  /** The edit is in the article. */
  | 'applied';

export interface CommentCard {
  comment: CommentOut;
  number: number;
  kind: CardKind;
  /** The edit that answers this comment within its selection, if one is on offer or applied. */
  proposal: EditProposalOut | null;
  /** Whether the comment's text is still marked in the article. */
  marked: boolean;
}

/** The number of each comment: those marked in the article in reading order, then any whose mark is not there. */
export function numberComments(comments: readonly CommentOut[], order: readonly string[]): Map<string, number> {
  const listed = new Set(comments.map((comment) => comment.id));
  const ids = [...order.filter((id) => listed.has(id)), ...comments.map(({ id }) => id).filter((id) => !order.includes(id))];
  return new Map(ids.map((id, index) => [id, index + 1]));
}

const answering = (proposals: readonly EditProposalOut[], commentId: string, status: EditProposalOut['status']) =>
  proposals.find((proposal) => proposal.in_scope && proposal.status === status && proposal.comment_ids.includes(commentId)) ?? null;

function kindOf(comment: CommentOut, proposals: readonly EditProposalOut[]): { kind: CardKind; proposal: EditProposalOut | null } {
  const pending = answering(proposals, comment.id, 'pending');
  if (pending) return { kind: 'proposed', proposal: pending };
  const stale = answering(proposals, comment.id, 'stale');
  if (stale) return { kind: 'stale', proposal: stale };
  if (comment.status === 'applied') return { kind: 'applied', proposal: answering(proposals, comment.id, 'accepted') };
  return { kind: comment.error === null ? 'pending' : 'failed', proposal: null };
}

/** The cards in reading order. */
export function buildCards(list: CommentList, order: readonly string[]): CommentCard[] {
  const numbers = numberComments(list.comments, order);
  return list.comments
    .map((comment) => ({ comment, number: numbers.get(comment.id) ?? 0, marked: order.includes(comment.id), ...kindOf(comment, list.proposals) }))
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
