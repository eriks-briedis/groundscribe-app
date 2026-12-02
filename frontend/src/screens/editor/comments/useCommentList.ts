import { useCallback } from 'react';

import type { ArticleRef } from '@/api/articles';
import { listComments, type CommentList } from '@/api/comments';

import { useRefreshedList, type RefreshedList } from '../useRefreshedList';

/** The article's comments and the edits proposed for them, read again whenever something may have changed them. */
export function useCommentList(article: ArticleRef): RefreshedList<CommentList> {
  return useRefreshedList(useCallback(() => listComments(article), [article]));
}
