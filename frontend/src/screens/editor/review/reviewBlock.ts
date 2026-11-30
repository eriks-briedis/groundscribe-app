/** What stops a review from being started now. */
export type ReviewBlock = 'running' | 'draft' | 'revising' | 'edits' | 'connection' | 'empty';

/** The reason for each, in words for the writer. The missing connection is said with a way to add one, so it has no sentence here. */
export const REVIEW_BLOCK_SENTENCE: Record<Exclude<ReviewBlock, 'connection'>, string> = {
  running: 'The article is being reviewed.',
  draft: 'A draft is being written. Review the article when it is done.',
  revising: 'The article is being revised. Review it when that is done.',
  edits: 'Edits are being written for your comments. Review the article when they are done.',
  empty: 'There is nothing to review yet. Write or draft the article first.',
};

interface Reasons {
  running: boolean;
  drafting: boolean;
  revising: boolean;
  fixing: boolean;
  connectionMissing: boolean;
  empty: boolean;
}

/** The first thing that stops a review, or `null` when none does. */
export function reviewBlock({ running, drafting, revising, fixing, connectionMissing, empty }: Reasons): ReviewBlock | null {
  if (running) return 'running';
  if (drafting) return 'draft';
  if (revising) return 'revising';
  if (fixing) return 'edits';
  if (connectionMissing) return 'connection';
  return empty ? 'empty' : null;
}

/** The reason for a block as a line for a button's tooltip, where there is room for no more than a sentence. */
export function reviewBlockTitle(block: ReviewBlock | null): string | undefined {
  if (block === null) return undefined;
  return block === 'connection' ? 'Reviewing needs a model connection. Add one in Settings.' : REVIEW_BLOCK_SENTENCE[block];
}
