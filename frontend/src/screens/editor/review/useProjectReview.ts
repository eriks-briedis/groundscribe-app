/**
 * The editorial review of an article: asked for from a form, followed while the model reads, and its notes decided.
 *
 * The review never changes the article. A note the writer accepts becomes a comment, and what a comment does next is
 * for the writer to ask.
 */
import { useMemo, useState, type RefObject } from 'react';

import type { Review, ReviewNote } from '@/api/review';
import type { EditorHandle } from '@/editor';

import type { DocumentSaving } from '../useDocumentSaving';
import type { ProjectComments } from '../comments/useProjectComments';

import { decidedNotes, openNotes } from './notes';
import { reviewBlock, type ReviewBlock } from './reviewBlock';
import { useNoteDecisions, type NoteDecisions } from './useNoteDecisions';
import type { ReviewRun } from './useReviewRun';

export interface ProjectReview {
  projectId: string;
  run: ReviewRun;
  decisions: NoteDecisions;
  /** The article's saving, for links that leave the editor and wait for it. */
  saving: DocumentSaving;
  review: Review | null;
  /** The notes that wait for a decision, in the order the editor gave them. */
  open: readonly ReviewNote[];
  /** How many wait, for the tab and the menu; `null` while a review is being written, which replaces them. */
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
  /** Starts the review from the form with the line the writer wrote, or with none given (`null`), and brings the panel up when it has started. */
  begin: (brief: string | null) => Promise<void>;
  /** Escape in the panel: focus goes back to the article. */
  returnToArticle: () => void;
}

interface Inputs {
  projectId: string;
  editor: RefObject<EditorHandle | null>;
  saving: DocumentSaving;
  run: ReviewRun;
  comments: ProjectComments;
  /** A draft is being written. */
  drafting: boolean;
  /** The article has no text. */
  empty: boolean;
  /** Brings the review panel into view. */
  showPanel: () => void;
}

const NONE: readonly ReviewNote[] = [];

export function useProjectReview({ projectId, editor, saving, run, comments, drafting, empty, showPanel }: Inputs): ProjectReview {
  const [formOpen, setFormOpen] = useState(false);
  const decisions = useNoteDecisions({ projectId, editor, run, comments });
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

  const closeForm = () => {
    setFormOpen(false);
    run.clearProblem();
  };

  const begin = async (brief: string | null) => {
    if (!(await run.start(brief))) return;
    setFormOpen(false);
    showPanel();
  };

  return {
    projectId,
    run,
    decisions,
    saving,
    review,
    open,
    waiting: run.running ? null : open.length,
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
