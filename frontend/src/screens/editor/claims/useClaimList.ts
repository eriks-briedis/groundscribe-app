import { useCallback } from 'react';

import type { ArticleRef } from '@/api/articles';
import { listClaims, type ArticleClaims } from '@/api/claims';

import { useRefreshedList, type RefreshedList } from '../useRefreshedList';

export { REFRESH_DELAY_MS } from '../useRefreshedList';

/** The article's claims, read again whenever something may have changed them. */
export function useClaimList(article: ArticleRef): RefreshedList<ArticleClaims> {
  return useRefreshedList(useCallback(() => listClaims(article), [article]));
}
