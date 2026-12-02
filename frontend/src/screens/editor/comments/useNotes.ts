import type { ArticleRef } from '@/api/articles';
import { saveComment, type CommentList, type CommentOut } from '@/api/comments';

import type { Actions } from '../claims/useAction';

import { newCommentId } from './commentId';
import { notesOf } from './cards';

export interface Notes {
  /** The notes on the whole article, oldest first. */
  notes: readonly CommentOut[];
  /** Those that wait for a revision. */
  pending: readonly CommentOut[];
  /** Adds a note. Whether it was added. */
  add: (body: string) => Promise<boolean>;
}

interface Inputs {
  article: ArticleRef;
  list: CommentList | null;
  refresh: () => Promise<void>;
  action: Actions;
}

const NONE: readonly CommentOut[] = [];

/** The notes on the whole article. Changing and deleting one is done as for any comment. */
export function useNotes({ article, list, refresh, action }: Inputs): Notes {
  const notes = list ? notesOf(list.comments) : NONE;
  const add = (body: string) =>
    action.run('add-note', async () => {
      // The browser makes the id, as it does for a comment on a passage.
      await saveComment(article, newCommentId(), { body: body.trim(), scope: 'article' });
      await refresh();
    });
  return { notes, pending: notes.filter(({ status }) => status === 'pending'), add };
}
