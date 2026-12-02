/** The whole of revising the article: the run, the review of what it wrote, and using or discarding it. */
import { type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import type { CommentList, CommentOut } from '@/api/comments';
import type { WaitingRevision } from '@/api/revision';
import type { EditorHandle } from '@/editor';

import type { ArticleClaimsState } from '../claims/useArticleClaims';
import type { DocumentSaving } from '../useDocumentSaving';
import { useCheckpoint } from '../useCheckpoint';

import { useRevisionRun, type RevisionRun } from './useRevisionRun';
import { useRevisionUse, type RevisionDecisions } from './useRevisionUse';

/** What stops a revision from being started now, in words for the writer; `null` when nothing does. */
export type RevisionBlock = 'revising' | 'waiting' | 'edits' | 'draft' | 'reviewing' | 'connection' | 'no-notes';

export interface ArticleRevision {
  run: RevisionRun;
  decisions: RevisionDecisions;
  /** The finished revision that is waiting for the writer to use or turn it down. A used one is not. */
  ready: WaitingRevision | null;
  /** The notes a revision would answer. */
  pending: readonly CommentOut[];
  blocked: RevisionBlock | null;
  /** Revises the article for the notes that wait. */
  revise: () => Promise<void>;
}

interface Inputs {
  article: ArticleRef;
  editor: RefObject<EditorHandle | null>;
  saving: DocumentSaving;
  claims: ArticleClaimsState;
  /** The notes on the whole article that wait for a revision. */
  pending: readonly CommentOut[];
  /** Edits are being written for comments, so the article is being read for them. */
  fixing: boolean;
  /** A draft is being written. */
  drafting: boolean;
  /** The editor is reading the article. */
  reviewing: boolean;
  adopt: (list: CommentList) => void;
  refreshComments: () => Promise<void>;
  afterUse: () => Promise<void>;
  undoDepth: number;
}

export function useArticleRevision({ article, editor, saving, claims, pending, fixing, drafting, reviewing, adopt, refreshComments, afterUse, undoDepth }: Inputs): ArticleRevision {
  const run = useRevisionRun({ article, saving, onNoConnection: claims.markConnectionMissing, onEnded: () => void refreshComments() });
  const { nameSaved } = useCheckpoint(saving, claims);
  const decisions = useRevisionUse({ article, editor, waiting: run.waiting, nameSaved, adopt, refreshComments, refreshRevision: run.refresh, afterUse, undoDepth });

  const ready = run.waiting !== null && !decisions.held.has(run.waiting.job_id) ? run.waiting : null;
  const blocked = ((): RevisionBlock | null => {
    if (run.running) return 'revising';
    if (ready !== null) return 'waiting';
    if (fixing) return 'edits';
    if (drafting) return 'draft';
    if (reviewing) return 'reviewing';
    if (claims.connection === 'none') return 'connection';
    return pending.length === 0 ? 'no-notes' : null;
  })();

  return { run, decisions, ready, pending, blocked, revise: () => run.start(null) };
}
