import { useCallback, useRef, type RefObject } from 'react';

import { decide, type CommentList, type ProposalDecision, type EditProposalOut } from '@/api/comments';
import type { EditorHandle, ProposalChoice, ReplaceResult } from '@/editor';

import { Refusal, type Actions } from '../claims/useAction';

import { appliedText, anchorOf, commentNumbers, scopeOf } from './proposalTargets';

interface Inputs {
  projectId: string;
  editor: RefObject<EditorHandle | null>;
  list: CommentList | null;
  /** The comments marked in the article, in reading order. */
  order: readonly string[];
  numbers: ReadonlyMap<string, number>;
  /** Takes the list the server answered a decision with. */
  adopt: (list: CommentList) => void;
  refresh: () => Promise<void>;
  action: Actions;
  /** What follows edits placed in the article: the text is saved, and its claims are looked at again. */
  afterPlacing: () => Promise<void>;
}

export interface ProposalDecisions {
  /** Each of these says whether it worked. */
  accept: (proposals: readonly EditProposalOut[]) => Promise<boolean>;
  reject: (proposals: readonly EditProposalOut[]) => Promise<boolean>;
  /** Takes accepted edits back out of the article. */
  undo: (proposals: readonly EditProposalOut[]) => Promise<boolean>;
  /** The editor's buttons on a proposal drawn in the article. */
  choose: (proposalId: string, choice: ProposalChoice) => Promise<void>;
  /** The editor found proposals whose text has changed. */
  markStale: (proposalIds: string[]) => void;
}

const decision = (proposal: EditProposalOut, kind: ProposalDecision['decision']): ProposalDecision => ({ proposal_id: proposal.id, decision: kind });

/** The lowest number of the comments a proposal answers; later in the article is higher. */
const position = (proposal: EditProposalOut, numbers: ReadonlyMap<string, number>) => Math.min(...commentNumbers(proposal, numbers), Number.MAX_SAFE_INTEGER);

function place(handle: EditorHandle, proposal: EditProposalOut): ReplaceResult {
  // An edit outside every selection answers no comment, so no comment's mark is carried onto it.
  const options = { keepComments: proposal.in_scope ? proposal.comment_ids : [] };
  const { target } = proposal;
  return target.kind === 'range'
    ? handle.replaceAnchor(anchorOf(target), proposal.replacement, options)
    : handle.replaceBlocks(target.block_ids, target.quote, proposal.replacement, options);
}

/**
 * Accepting, rejecting and taking back proposed edits.
 *
 * The article changes first and the server is told afterwards, and only of
 * what did change: an edit whose text moved on is reported as stale. If the
 * server cannot be told, the changes are undone again, so what the article
 * says and what the server believes never part.
 */
export function useProposalDecisions({ projectId, editor, list, order, numbers, adopt, refresh, action, afterPlacing }: Inputs): ProposalDecisions {
  // Proposals the article has taken in: their text is gone from where they pointed, which is not for the editor to call stale.
  const placed = useRef(new Set<string>());

  const send = useCallback(async (decisions: ProposalDecision[]) => adopt(await decide(projectId, decisions)), [projectId, adopt]);

  const accept = (proposals: readonly EditProposalOut[]) =>
    action.run('accept', async () => {
      const handle = editor.current;
      if (!handle || proposals.length === 0) return;
      const decisions: ProposalDecision[] = [];
      const taken: EditProposalOut[] = [];
      // From the end of the article towards the start, so that what is placed does not move what is still to be.
      for (const proposal of [...proposals].sort((a, b) => position(b, numbers) - position(a, numbers))) {
        placed.current.add(proposal.id);
        const result = place(handle, proposal);
        if (result.status === 'replaced') taken.push(proposal);
        decisions.push(decision(proposal, result.status === 'replaced' ? 'accepted' : 'stale'));
      }
      try {
        await send(decisions);
      } catch (failure) {
        for (const proposal of taken) {
          handle.undo();
          placed.current.delete(proposal.id);
        }
        throw failure;
      }
      if (taken.length > 0) await afterPlacing();
    });

  const reject = (proposals: readonly EditProposalOut[]) =>
    action.run('reject', () => send(proposals.map((proposal) => decision(proposal, 'rejected'))));

  const undo = (proposals: readonly EditProposalOut[]) =>
    action.run('undo', async () => {
      const handle = editor.current;
      if (!handle) return;
      const decisions: ProposalDecision[] = [];
      let kept = 0;
      for (const proposal of proposals) {
        const commentId = proposal.comment_ids.find((id) => order.includes(id));
        const result = commentId === undefined ? null : handle.replaceComment(commentId, proposal.original, scopeOf(proposal.target), appliedText(proposal));
        if (result?.status === 'replaced') decisions.push(decision(proposal, 'undone'));
        else kept += 1;
      }
      if (decisions.length > 0) {
        try {
          await send(decisions);
        } catch (failure) {
          for (let step = 0; step < decisions.length; step += 1) handle.undo();
          throw failure;
        }
        for (const { proposal_id: id } of decisions) placed.current.delete(id);
      }
      if (kept > 0) throw new Refusal('The text changed since the edit was placed, so it cannot be taken back here. Use Undo in the toolbar instead.');
    });

  const choose = async (proposalId: string, choice: ProposalChoice) => {
    const proposal = list?.proposals.find(({ id }) => id === proposalId);
    if (proposal) await (choice === 'accept' ? accept([proposal]) : reject([proposal]));
  };

  const markStale = useCallback(
    (proposalIds: string[]) => {
      const fresh = proposalIds.filter((id) => !placed.current.has(id));
      if (fresh.length === 0) return;
      // The server may have decided them already; either way its list is the one to go by.
      decide(projectId, fresh.map((id): ProposalDecision => ({ proposal_id: id, decision: 'stale' }))).then(adopt, () => void refresh());
    },
    [projectId, adopt, refresh],
  );

  return { accept, reject, undo, choose, markStale };
}
