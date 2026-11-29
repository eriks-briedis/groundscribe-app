import { useEffect, useState } from 'react';

import { listClaims, type Claim } from '@/api/claims';

/** The claims marked in the article, for the footnotes. Without them the export is the same without footnotes: nothing here can stop it. */
export function useExportClaims(projectId: string): readonly Claim[] {
  const [claims, setClaims] = useState<readonly Claim[]>([]);

  useEffect(() => {
    let current = true;
    listClaims(projectId).then(
      (listed) => current && setClaims(listed.claims),
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [projectId]);

  return claims;
}
