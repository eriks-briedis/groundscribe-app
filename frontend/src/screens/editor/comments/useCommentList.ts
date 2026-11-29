import { useCallback } from 'react';

import { listComments, type CommentList } from '@/api/comments';

import { useRefreshedList, type RefreshedList } from '../useRefreshedList';

/** The project's comments and the edits proposed for them, read again whenever something may have changed them. */
export function useCommentList(projectId: string): RefreshedList<CommentList> {
  return useRefreshedList(useCallback(() => listComments(projectId), [projectId]));
}
