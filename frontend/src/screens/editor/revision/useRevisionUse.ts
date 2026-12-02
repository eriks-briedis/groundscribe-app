/**
 * Using a revision, or turning it down.
 *
 * Using it is one sequence, in this order: the article as it stands is saved and named, so the text it
 * replaces can be found; the article is replaced in the editor as one step that can be undone; and only then
 * is the server told. The server is told after the article has changed and never before, and the article is
 * never changed back when the telling fails: the decision waits, as a decision about a proposed edit does.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { ApiError } from '@/api/client';
import type { CommentList } from '@/api/comments';
import { decideRevision, type RevisionDecision, type WaitingRevision } from '@/api/revision';
import { markdownToDocument, type ApplyRevisionResult, type EditorHandle } from '@/editor';

import { failureSentence } from '../claims/useAction';
import { useHeldDecisions } from '../comments/useHeld';

/** The name the version that holds the replaced text is given. */
export const BEFORE_REVISION = 'Before revision';

/** The revision that was used, for as long as using it is still the last thing done to the article. */
export interface UsedRevision {
  counts: ApplyRevisionResult;
  /** The editor's undo depth right after, which tells whether anything has been done since. */
  depth: number;
}

export interface RevisionDecisions {
  reviewing: boolean;
  review: () => void;
  closeReview: () => void;
  /** Using or discarding is under way. */
  busy: boolean;
  /** Why the last attempt to use or discard did not go through. */
  problem: string | null;
  /** The revision is in the article but the server could not be told; this is why. */
  unsent: string | null;
  /** The jobs the article has acted on that the server may not know about yet. */
  held: ReadonlySet<string>;
  used: UsedRevision | null;
  use: () => Promise<void>;
  discard: () => Promise<void>;
  /** Tells the server again that the revision was used. */
  resend: () => Promise<void>;
  /** Takes the revision back out of the article. */
  undo: () => void;
  dismissUsed: () => void;
}

interface Inputs {
  article: ArticleRef;
  editor: RefObject<EditorHandle | null>;
  waiting: WaitingRevision | null;
  /** Saves the article and names the version that save left; false when it could not be saved. */
  nameSaved: (article: ArticleRef, name: string) => Promise<boolean>;
  /** Takes the list of comments the server answered a decision with. */
  adopt: (list: CommentList) => void;
  refreshComments: () => Promise<void>;
  refreshRevision: () => Promise<void>;
  /** What follows text that did not come from typing: it is saved, and its claims are looked at again. */
  afterUse: () => Promise<void>;
  /** The editor's undo depth now. */
  undoDepth: number;
}

export function useRevisionUse({ article, editor, waiting, nameSaved, adopt, refreshComments, refreshRevision, afterUse, undoDepth }: Inputs): RevisionDecisions {
  const [reviewing, setReviewing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [used, setUsed] = useState<UsedRevision | null>(null);
  const working = useRef(false);
  const { held, hold, release } = useHeldDecisions<'accepted'>();

  const waitingJob = waiting?.job_id ?? null;
  // Nothing is left to review once the revision is gone, whichever way.
  useEffect(() => {
    if (waitingJob === null) setReviewing(false);
  }, [waitingJob]);
  // Anything done since using it, or taking it back, ends the offer to undo it.
  useEffect(() => {
    if (used !== null && undoDepth !== used.depth) setUsed(null);
  }, [used, undoDepth]);

  /**
   * Tells the server. Whether it was told. Only a decision to use the revision is held when it cannot be sent: the
   * article is ahead of the server then. A revision that could not be turned down is still waiting, and says why.
   */
  const send = useCallback(
    async (jobId: string, decision: RevisionDecision): Promise<boolean> => {
      const ahead = decision === 'accepted';
      if (ahead) hold(new Map([[jobId, { decision, problem: null }]]));
      try {
        adopt(await decideRevision(article, jobId, decision));
        release([jobId]);
        await refreshRevision();
        return true;
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 409) {
          // The server no longer has it waiting, so there is nothing to tell it: what it says now is what is.
          release([jobId]);
          setProblem(failure.detail);
          await Promise.all([refreshComments(), refreshRevision()]);
          return false;
        }
        if (ahead) hold(new Map([[jobId, { decision, problem: failureSentence(failure) }]]));
        else setProblem(failureSentence(failure));
        void refreshComments();
        return false;
      }
    },
    [article, adopt, hold, release, refreshComments, refreshRevision],
  );

  const guarded = useCallback(async (work: () => Promise<void>) => {
    if (working.current) return;
    working.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } finally {
      working.current = false;
      setBusy(false);
    }
  }, []);

  const use = useCallback(
    () =>
      guarded(async () => {
        const handle = editor.current;
        if (!handle || waiting === null) return;
        try {
          // The text that is replaced stays in the version history, under a name that finds it.
          if (!(await nameSaved(article, BEFORE_REVISION))) {
            setProblem('Your article could not be saved, so the revision was not used. Try again when it is saved.');
            return;
          }
        } catch (failure) {
          setProblem(failure instanceof ApiError ? failure.detail : 'The earlier text could not be kept as a version, so the revision was not used.');
          return;
        }
        let counts: ApplyRevisionResult;
        try {
          counts = handle.applyRevision(markdownToDocument(waiting.markdown));
        } catch {
          setProblem('The revision could not be placed in the article, which is as it was.');
          return;
        }
        setUsed({ counts, depth: handle.undoDepth() });
        setReviewing(false);
        await send(waiting.job_id, 'accepted');
        // The article changed whether or not the server could be told.
        await afterUse();
      }),
    [guarded, editor, waiting, nameSaved, article, send, afterUse],
  );

  const discard = useCallback(
    () =>
      guarded(async () => {
        if (waiting === null) return;
        if (await send(waiting.job_id, 'discarded')) setReviewing(false);
      }),
    [guarded, waiting, send],
  );

  const resend = useCallback(
    () =>
      guarded(async () => {
        const [jobId, waitingToSend] = [...held].find(([, each]) => each.problem !== null) ?? [];
        if (jobId === undefined || waitingToSend === undefined) return;
        await send(jobId, waitingToSend.decision);
      }),
    [guarded, held, send],
  );

  const unsent = [...held.values()].find((each) => each.problem !== null)?.problem ?? null;

  return {
    reviewing,
    review: () => setReviewing(true),
    closeReview: () => setReviewing(false),
    busy,
    problem,
    unsent,
    held: new Set(held.keys()),
    used,
    use,
    discard,
    resend,
    undo: () => {
      editor.current?.undo();
      editor.current?.focus();
    },
    dismissUsed: () => setUsed(null),
  };
}
