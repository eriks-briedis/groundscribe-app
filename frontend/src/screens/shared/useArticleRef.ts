import { useMemo } from 'react';

import type { ArticleRef } from '@/api/articles';

/** Which article a screen is about, as one value that stays the same until the address names another. */
export function useArticleRef(projectId: string, articleId: string): ArticleRef {
  return useMemo(() => ({ projectId, articleId }), [projectId, articleId]);
}
