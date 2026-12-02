/**
 * What the writer does with the notes of a review: accepting one makes a comment of it, discarding one sets it aside,
 * and either can be taken back.
 *
 * The server only records the decision. The comment is made first, through the comment routes and with the mark
 * placed by the browser as when the writer comments on a selection, and then the server is told which comment it is.
 */
import { useRef, useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { deleteComment, listComments, saveComment } from '@/api/comments';
import { decideNote, type ReviewNote } from '@/api/review';
import type { Anchor, EditorHandle } from '@/editor';

import { Refusal, useAction } from '../claims/useAction';
import { newCommentId } from '../comments/commentId';
import type { ArticleComments } from '../comments/useArticleComments';

import { acceptedSummary, anchorOf, openNotes, withContext } from './notes';
import type { ReviewRun } from './useReviewRun';

export interface NoteDecisions {
  /** The name of the action that is under way, or `null`. */
  busy: string | null;
  /** The sentence for the last action that failed. */
  problem: string | null;
  /** What accepting all did, until the next thing the writer does. */
  summary: string | null;
  /** Notes whose passage was looked for in the article, when one was shown or accepted, and was not there, with the words each would be kept with. */
  gone: ReadonlyMap<string, string>;
  /** The note whose passage was shown in the article last. */
  shownId: string | null;
  /** Makes a comment of the note, in these words (its own when none are given). The note stays open if its passage is gone. */
  accept: (note: ReviewNote, words?: string) => Promise<boolean>;
  /** Makes a note on the whole article of a note whose passage is gone. */
  keepOnWholeArticle: (note: ReviewNote) => Promise<boolean>;
  discard: (note: ReviewNote) => Promise<boolean>;
  /** Opens the note again. A comment it made is removed if nothing has been done with it. */
  undo: (note: ReviewNote) => Promise<boolean>;
  acceptAll: () => Promise<boolean>;
  /** Shows the note's passage in the article. */
  show: (note: ReviewNote) => void;
  /** Whether the comment an accepted note made is still there. Until the comments are read, it is taken to be. */
  hasComment: (commentId: string) => boolean;
  /**
   * Where the keyboard goes once the notes have changed after the writer decided on one with it: the id of the note, or
   * `all`. Asked for once, and `null` when the notes changed for another reason, such as a new review, or the
   * keyboard was elsewhere.
   */
  takeFocusRequest: () => string | null;
}

interface Inputs {
  article: ArticleRef;
  editor: RefObject<EditorHandle | null>;
  run: ReviewRun;
  comments: Pick<ArticleComments, 'loaded' | 'cards' | 'notes' | 'reload'>;
}

type Outcome = 'accepted' | 'gone';

const NOT_OPEN = 'The article is not open yet. Try again in a moment.';

export function useNoteDecisions({ article, editor, run, comments }: Inputs): NoteDecisions {
  const action = useAction();
  const [summary, setSummary] = useState<string | null>(null);
  const [gone, setGone] = useState<ReadonlyMap<string, string>>(new Map());
  const [shownId, setShownId] = useState<string | null>(null);
  const focusRequest = useRef<string | null>(null);

  const markGone = (noteId: string, words: string) => setGone((known) => new Map(known).set(noteId, words));

  /** What the writer decided with: whether the keyboard was on a note or on Accept all, so that it can follow. */
  const begin = (from: string) => {
    setSummary(null);
    focusRequest.current = document.activeElement?.closest('[data-note-id], .review-footer') ? from : null;
  };

  /** Runs a decision, which says whether it changed the notes. One that did not asks for no move of the keyboard. */
  const decide = async (name: string, work: () => Promise<boolean>) => {
    let changed = false;
    const worked = await action.run(name, async () => {
      changed = await work();
    });
    if (!worked || !changed) focusRequest.current = null;
    return worked;
  };

  const forget = (noteId: string) =>
    setGone((known) => {
      const next = new Map(known);
      next.delete(noteId);
      return next;
    });

  const commentOf = (commentId: string) => comments.cards.find(({ comment }) => comment.id === commentId)?.comment ?? comments.notes.notes.find(({ id }) => id === commentId);

  /** The comment is taken out again, when the server could not be told of the note it came from. */
  const unmake = async (commentId: string) => {
    await deleteComment(article, commentId).catch(() => undefined);
    editor.current?.removeAnnotation('comment', commentId);
  };

  /** Makes the comment, then tells the server. A passage that is gone makes nothing. */
  const accepting = async (note: ReviewNote, words: string, anchor: Anchor | null): Promise<Outcome> => {
    // The browser makes the id, so the mark and the row can be made side by side and the mark is in the article at once.
    const id = newCommentId();
    const body = words.trim();
    if (anchor === null) {
      await saveComment(article, id, { body, scope: 'article' });
    } else {
      const handle = editor.current;
      if (handle === null) throw new Refusal(NOT_OPEN);
      const marked = handle.addCommentAt(id, anchor);
      if (marked === null) return 'gone';
      try {
        await saveComment(article, id, { body, quote: marked, scope: 'selection' });
      } catch (failure) {
        handle.removeAnnotation('comment', id);
        throw failure;
      }
    }
    try {
      await decideNote(article, note.id, 'accepted', id);
    } catch (failure) {
      await unmake(id);
      throw failure;
    }
    return 'accepted';
  };

  const settled = async () => {
    comments.reload();
    await run.refresh();
  };

  const accept = (note: ReviewNote, words: string = note.body) =>
    decide(note.id, async () => {
      begin(note.id);
      // The passage is looked for again, so that text that was brought back makes the note placeable again.
      if ((await accepting(note, words, anchorOf(note))) === 'gone') {
        markGone(note.id, words);
        return false;
      }
      forget(note.id);
      await settled();
      return true;
    });

  const keepOnWholeArticle = (note: ReviewNote) =>
    decide(note.id, async () => {
      begin(note.id);
      // The passage is not there to point at, so the words say what the note was about.
      await accepting(note, withContext(note.quote, gone.get(note.id) ?? note.body), null);
      forget(note.id);
      await settled();
      return true;
    });

  const discard = (note: ReviewNote) =>
    decide(note.id, async () => {
      begin(note.id);
      await decideNote(article, note.id, 'discarded');
      forget(note.id);
      await run.refresh();
      return true;
    });

  const undo = (note: ReviewNote) =>
    decide(note.id, async () => {
      begin(note.id);
      // The comments are read now: the list on screen may not have caught up with a comment made a moment ago.
      const made = note.comment_id === null ? undefined : (await listComments(article)).comments.find(({ id }) => id === note.comment_id);
      // A comment the writer has already worked on, or removed, is theirs to keep or to have gone.
      if (made?.status === 'pending') {
        await deleteComment(article, made.id);
        editor.current?.removeAnnotation('comment', made.id);
      }
      await decideNote(article, note.id, 'reopened');
      await settled();
      return true;
    });

  const acceptAll = () =>
    decide('accept-all', async () => {
      const { review } = run;
      if (review === null) return false;
      begin('all');
      let accepted = 0;
      let unplaced = 0;
      try {
        for (const note of openNotes(review)) {
          const words = gone.get(note.id) ?? note.body;
          if ((await accepting(note, words, anchorOf(note))) === 'gone') {
            unplaced += 1;
            markGone(note.id, words);
          } else {
            accepted += 1;
            forget(note.id);
          }
        }
      } finally {
        setSummary(acceptedSummary(accepted, unplaced));
        await settled();
      }
      return accepted > 0;
    });

  const show = (note: ReviewNote) => {
    const anchor = anchorOf(note);
    const handle = editor.current;
    // An article that is not open yet has not lost the passage.
    if (anchor === null || handle === null) return;
    setShownId(note.id);
    if (handle.showPassage(anchor)) forget(note.id);
    else markGone(note.id, gone.get(note.id) ?? note.body);
  };

  const takeFocusRequest = () => {
    const from = focusRequest.current;
    focusRequest.current = null;
    return from;
  };

  const hasComment = (commentId: string) => !comments.loaded || commentOf(commentId) !== undefined;

  return { busy: action.busy, problem: action.error, summary, gone, shownId, accept, keepOnWholeArticle, discard, undo, acceptAll, show, hasComment, takeFocusRequest };
}
