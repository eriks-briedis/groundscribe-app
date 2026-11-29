import { type RefObject } from 'react';

import { deleteComment, saveComment, type CommentOut } from '@/api/comments';
import type { EditorHandle } from '@/editor';

import type { Actions } from '../claims/useAction';

interface Inputs {
  projectId: string;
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
export function useCommentActions({ projectId, editor, refresh, action }: Inputs): CommentActions {
  const edit = (comment: CommentOut, body: string) =>
    action.run('edit', async () => {
      await saveComment(projectId, comment.id, { body: body.trim(), quote: comment.quote });
      await refresh();
    });

  const remove = (commentId: string) =>
    action.run('delete', async () => {
      // The mark goes only once the server has let the comment go, so a refusal leaves both in place.
      await deleteComment(projectId, commentId);
      editor.current?.removeAnnotation('comment', commentId);
      await refresh();
    });

  return { edit, remove };
}
