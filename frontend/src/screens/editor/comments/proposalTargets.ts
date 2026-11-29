/** Proposals as the editor draws and applies them. */
import type { EditTarget, EditProposalOut } from '@/api/comments';
import type { CommentScope, EditorEdit, EditorProposal, EditorProposalTarget } from '@/editor';
import { BLOCK_SEPARATOR, markdownInlineText, markdownTextBlocks } from '@/editor';

export function editorTarget(target: EditTarget): EditorProposalTarget {
  if (target.kind === 'range') {
    return { kind: 'range', anchor: { blockId: target.block_id, start: target.start, end: target.end, quote: target.quote }, code: target.code };
  }
  return { kind: 'blocks', blockIds: target.block_ids, quote: target.quote, inPlace: target.in_place };
}

/** What placing a proposal in the article needs: the comments it answers keep their marks, and a range is found by them. */
export function editorEdit(proposal: EditProposalOut): EditorEdit {
  return { target: editorTarget(proposal.target), replacement: proposal.replacement, commentIds: proposal.in_scope ? proposal.comment_ids : [] };
}

/** The proposal as the editor draws it. `number` is the comment it answers, or `null` for a suggestion outside every selection. */
export function editorProposal(proposal: EditProposalOut, numbers: ReadonlyMap<string, number>): EditorProposal {
  const answered = proposal.in_scope ? commentNumbers(proposal, numbers) : [];
  return { id: proposal.id, number: answered.length > 0 ? Math.min(...answered) : null, ...editorEdit(proposal) };
}

/** The numbers of the comments a proposal answers, for those that are still in the article. */
export function commentNumbers(proposal: EditProposalOut, numbers: ReadonlyMap<string, number>): number[] {
  return proposal.comment_ids.flatMap((id) => numbers.get(id) ?? []);
}

/** What taking an applied proposal back must find where the comment's mark is. */
export function appliedText(proposal: EditProposalOut): string {
  const { target, replacement } = proposal;
  // Code has no formatting to read: what was inserted is the replacement itself.
  if (target.kind === 'range' && target.code) return replacement;
  return target.kind === 'range' ? markdownInlineText(replacement) : markdownTextBlocks(replacement).join(BLOCK_SEPARATOR);
}

export function scopeOf(target: EditTarget): CommentScope {
  return target.kind === 'range' ? { kind: 'range' } : { kind: 'blocks', blockIds: target.block_ids, inPlace: target.in_place };
}
