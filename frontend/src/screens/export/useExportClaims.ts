import { useCallback, useEffect, useState } from 'react';

import { listClaims, type Claim } from '@/api/claims';

export interface ExportClaims {
  /** `failed` leaves the claims empty: the export is then the same without footnotes. */
  status: 'loading' | 'ready' | 'failed';
  claims: readonly Claim[];
  /** Reads the claims again after a failure. */
  retry: () => void;
}

const NO_CLAIMS: readonly Claim[] = [];

/** The claims marked in the article, for the footnotes. Nothing here can stop the export itself. */
export function useExportClaims(projectId: string): ExportClaims {
  const [read, setRead] = useState<Pick<ExportClaims, 'status' | 'claims'>>({ status: 'loading', claims: NO_CLAIMS });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    setRead({ status: 'loading', claims: NO_CLAIMS });
    listClaims(projectId).then(
      (listed) => current && setRead({ status: 'ready', claims: listed.claims }),
      () => current && setRead({ status: 'failed', claims: NO_CLAIMS }),
    );
    return () => {
      current = false;
    };
  }, [projectId, attempt]);

  const retry = useCallback(() => setAttempt((count) => count + 1), []);
  return { ...read, retry };
}
