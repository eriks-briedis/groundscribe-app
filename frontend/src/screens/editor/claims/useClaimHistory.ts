import { useEffect, useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { getClaim, type Claim, type ClaimEvent } from '@/api/claims';

/** What happened to a claim, read when it is opened and again whenever the claim changes. */
export function useClaimHistory(article: ArticleRef, claim: Claim): ClaimEvent[] | null {
  // Everything an action or a check can change; a state that stays as it was still gets a new line.
  const version = `${claim.updated_at}|${claim.checked_at}|${claim.evidence.length}`;
  const [events, setEvents] = useState<ClaimEvent[] | null>(null);

  useEffect(() => {
    let current = true;
    getClaim(article, claim.id).then(
      (detail) => current && setEvents(detail.events),
      // The panel is still right without its history, which is read again with the next change.
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [article, claim.id, version]);

  return events;
}
