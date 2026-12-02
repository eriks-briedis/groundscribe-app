/**
 * The editorial review of an article: asked for from a form, followed while the model reads, and its notes decided.
 *
 * The review never changes the article. A note the writer accepts becomes a comment, and what a comment does next is
 * for the writer to ask.
 */
import { useMemo, useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import type { Review, ReviewNote } from '@/api/review';
import type { EditorHandle } from '@/editor';

import type { DocumentSaving } from '../useDocumentSaving';
import type { ArticleComments } from '../comments/useArticleComments';

import { decidedNotes, isUnweighed, openNotes, optional, toSettle } from './notes';
import { reviewBlock, type ReviewBlock } from './reviewBlock';
import { useNoteDecisions, type NoteDecisions } from './useNoteDecisions';
import type { ReviewRun } from './useReviewRun';

export interface ArticleReview {
  article: ArticleRef;
  run: ReviewRun;
  decisions: NoteDecisions;
  /** The article's saving, for links that leave the editor and wait for it. */
  saving: DocumentSaving;
  review: Review | null;
  /** The notes that wait for a decision, in the order the editor gave them. */
  open: readonly ReviewNote[];
  /** The open notes that publication should wait for. */
  mustSettle: readonly ReviewNote[];
  /** The open notes that are polish: the article can be published without them. */
  optionalNotes: readonly ReviewNote[];
  /** The review was made before notes were weighed: it has no must and no optional notes to tell apart. */
  unweighed: boolean;
  /**
   * What the tab and the menu count: the open notes to settle before publishing. `null`, so that no number is shown, while a
   * review is being written and while only optional notes are open.
   */
  waiting: number | null;
  decided: readonly ReviewNote[];
  /** The article has been saved since the review was written. */
  changedSince: boolean;
  /** What stops a review from being started now, or `null`. */
  blocked: ReviewBlock | null;
  /** The form for the line to the editor is showing. */
  formOpen: boolean;
  openForm: () => void;
  closeForm: () => void;
  /**
   * Starts the review from the form with the line the writer wrote, or with none given (`null`), over again or not, and
   * brings the panel up when it has started.
   */
  begin: (brief: string | null, fresh: boolean) => Promise<void>;
  /** Escape in the panel: focus goes back to the article. */
  returnToArticle: () => void;
}

interface Inputs {
  article: ArticleRef;
  editor: RefObject<EditorHandle | null>;
  saving: DocumentSaving;
  run: ReviewRun;
  comments: ArticleComments;
  /** A draft is being written. */
  drafting: boolean;
  /** The article has no text. */
  empty: boolean;
  /** Brings the review panel into view. */
  showPanel: () => void;
}

const NONE: readonly ReviewNote[] = [];

export function useArticleReview({ article, editor, saving, run, comments, drafting, empty, showPanel }: Inputs): ArticleReview {
  const [formOpen, setFormOpen] = useState(false);
  const decisions = useNoteDecisions({ article, editor, run, comments });
  const { review } = run;

  const blocked = reviewBlock({
    running: run.running,
    drafting,
    revising: comments.revision.run.running,
    fixing: comments.fixing.running,
    connectionMissing: comments.connection === 'none',
    empty,
  });

  const open = useMemo(() => (review ? openNotes(review) : NONE), [review]);
  const decided = useMemo(() => (review ? decidedNotes(review) : NONE), [review]);
  const unweighed = review !== null && isUnweighed(review);
  const mustSettle = useMemo(() => (unweighed ? open : toSettle(open)), [open, unweighed]);
  const optionalNotes = useMemo(() => (unweighed ? NONE : optional(open)), [open, unweighed]);

  const closeForm = () => {
    setFormOpen(false);
    run.clearProblem();
  };

  const begin = async (brief: string | null, fresh: boolean) => {
    if (!(await run.start(brief, fresh))) return;
    setFormOpen(false);
    showPanel();
  };

  return {
    article,
    run,
    decisions,
    saving,
    review,
    open,
    mustSettle,
    optionalNotes,
    unweighed,
    waiting: run.running || (mustSettle.length === 0 && optionalNotes.length > 0) ? null : mustSettle.length,
    decided,
    changedSince: review !== null && review.current_revision_ordinal !== review.revision_ordinal,
    blocked,
    formOpen,
    openForm: () => setFormOpen(true),
    closeForm,
    begin,
    returnToArticle: () => editor.current?.focus(),
  };
}
