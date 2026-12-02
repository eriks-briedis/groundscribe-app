import { type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { deleteComment, reworded, saveComment, type CommentOut } from '@/api/comments';
import type { EditorHandle } from '@/editor';

import type { Actions } from '../claims/useAction';

interface Inputs {
  article: ArticleRef;
  editor: RefObject<EditorHandle | null>;
  refresh: () => Promise<void>;
  action: Actions;
}

export interface CommentActions {
  /** Changes what a comment asks for. The server sets aside any edit that was proposed for the old words. */
  edit: (comment: CommentOut, body: string) => Promise<boolean>;
  /** Deletes the comment and takes its mark out of the article. */
  remove: (commentId: string) => Promise<boolean>;
}

/** Changing and deleting the comments that were made. */
export function useCommentActions({ article, editor, refresh, action }: Inputs): CommentActions {
  const edit = (comment: CommentOut, body: string) =>
    action.run('edit', async () => {
      await saveComment(article, comment.id, reworded(comment, body.trim()));
      await refresh();
    });

  const remove = (commentId: string) =>
    action.run('delete', async () => {
      // The mark goes only once the server has let the comment go, so a refusal leaves both in place.
      await deleteComment(article, commentId);
      editor.current?.removeAnnotation('comment', commentId);
      await refresh();
    });

  return { edit, remove };
}
