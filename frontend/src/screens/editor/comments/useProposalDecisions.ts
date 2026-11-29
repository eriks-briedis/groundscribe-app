import { useCallback, useMemo, useState, type RefObject } from 'react';

import { decide, type CommentList, type ProposalDecision, type EditProposalOut } from '@/api/comments';
import type { EditorHandle, ProposalChoice } from '@/editor';

import { failureSentence, Refusal, type Actions } from '../claims/useAction';

import { appliedText, commentNumbers, editorEdit, scopeOf } from './proposalTargets';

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
  /** Sends a decision again whose first sending failed. */
  resend: (proposal: EditProposalOut) => Promise<boolean>;
  /** Proposals the article has already acted on, which the server may not know yet: they are not drawn, and are not for the editor to call unplaced. */
  held: ReadonlySet<string>;
  /** Of those, the ones the server could not be told about, with the reason. */
  unsent: ReadonlyMap<string, string>;
}

type Kind = ProposalDecision['decision'];

/** A decision about text the article has already changed. `problem` is why it could not be sent, or `null` while it is on its way. */
interface Held {
  decision: Kind;
  problem: string | null;
}

const decision = (proposal: EditProposalOut, kind: Kind): ProposalDecision => ({ proposal_id: proposal.id, decision: kind });

/** The lowest number of the comments a proposal answers; later in the article is higher. */
const position = (proposal: EditProposalOut, numbers: ReadonlyMap<string, number>) => Math.min(...commentNumbers(proposal, numbers), Number.MAX_SAFE_INTEGER);

/** Whether the list already says what the decision would make it say. */
function settled({ decision: kind }: Held, proposal: EditProposalOut | undefined): boolean {
  if (!proposal) return true;
  return kind === 'undone' ? proposal.status === 'pending' : proposal.status === kind;
}

/**
 * Accepting, rejecting and taking back proposed edits.
 *
 * The article changes first and the server is told afterwards, and only of
 * what did change: an edit whose text moved on is reported as stale only when
 * the writer tried to accept it. The writer keeps typing while the server is
 * told, so the article is never changed back when it cannot be: it is ahead
 * of the server, which only keeps a ledger, and the decision waits for another
 * try. Text silently turned back, or typing undone with it, would be worse.
 */
export function useProposalDecisions({ projectId, editor, list, order, numbers, adopt, refresh, action, afterPlacing }: Inputs): ProposalDecisions {
  const [held, setHeld] = useState<ReadonlyMap<string, Held>>(new Map());

  const hold = useCallback((changes: ReadonlyMap<string, Held>) => {
    setHeld((current) => new Map([...current, ...changes]));
  }, []);
  const release = useCallback((ids: readonly string[]) => {
    setHeld((current) => new Map([...current].filter(([id]) => !ids.includes(id))));
  }, []);

  /** Tells the server of decisions about text that has changed. Whether it was told. */
  const send = useCallback(
    async (decisions: readonly ProposalDecision[]): Promise<boolean> => {
      const ids = decisions.map(({ proposal_id: id }) => id);
      hold(new Map(decisions.map(({ proposal_id: id, decision: kind }) => [id, { decision: kind, problem: null }])));
      try {
        adopt(await decide(projectId, decisions));
        release(ids);
        return true;
      } catch (failure) {
        const problem = failureSentence(failure);
        hold(new Map(decisions.map(({ proposal_id: id, decision: kind }) => [id, { decision: kind, problem }])));
        // The server's list is the one to go by, whatever it had decided before the answer was lost.
        void refresh();
        return false;
      }
    },
    [projectId, adopt, refresh, hold, release],
  );

  const accept = (proposals: readonly EditProposalOut[]) =>
    action.run('accept', async () => {
      const handle = editor.current;
      if (!handle || proposals.length === 0) return;
      const decisions: ProposalDecision[] = [];
      let taken = false;
      // From the end of the article towards the start, so that what is placed does not move what is still to be.
      for (const proposal of [...proposals].sort((a, b) => position(b, numbers) - position(a, numbers))) {
        const placed = handle.replaceProposal(editorEdit(proposal)).status === 'replaced';
        taken ||= placed;
        decisions.push(decision(proposal, placed ? 'accepted' : 'stale'));
      }
      if ((await send(decisions)) && taken) await afterPlacing();
    });

  const reject = (proposals: readonly EditProposalOut[]) =>
    action.run('reject', async () => {
      adopt(await decide(projectId, proposals.map((proposal) => decision(proposal, 'rejected'))));
    });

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
      if (decisions.length > 0) await send(decisions);
      if (kept > 0) throw new Refusal('The text changed since the edit was placed, so it cannot be taken back here. Use Undo in the toolbar instead.');
    });

  const resend = (proposal: EditProposalOut) =>
    action.run('resend', async () => {
      const waiting = held.get(proposal.id);
      if (!waiting) return;
      if ((await send([decision(proposal, waiting.decision)])) && waiting.decision === 'accepted') await afterPlacing();
    });

  const choose = async (proposalId: string, choice: ProposalChoice) => {
    const proposal = list?.proposals.find(({ id }) => id === proposalId);
    if (proposal) await (choice === 'accept' ? accept([proposal]) : reject([proposal]));
  };

  // A decision the list already shows has nothing left to send, however the answer to it got lost.
  const open = useMemo(() => {
    const byId = new Map((list?.proposals ?? []).map((proposal) => [proposal.id, proposal]));
    return new Map([...held].filter(([id, waiting]) => waiting.problem === null || !settled(waiting, byId.get(id))));
  }, [held, list]);
  const heldIds = useMemo(() => new Set(open.keys()), [open]);
  const unsent = useMemo(() => new Map([...open].flatMap(([id, { problem }]) => (problem === null ? [] : [[id, problem] as const]))), [open]);

  return { accept, reject, undo, choose, resend, held: heldIds, unsent };
}
