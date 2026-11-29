import { useCallback } from 'react';

import { listClaims, type ProjectClaims } from '@/api/claims';

import { useRefreshedList, type RefreshedList } from '../useRefreshedList';

export { REFRESH_DELAY_MS } from '../useRefreshedList';

/** The project's claims, read again whenever something may have changed them. */
export function useClaimList(projectId: string): RefreshedList<ProjectClaims> {
  return useRefreshedList(useCallback(() => listClaims(projectId), [projectId]));
}
