import { useEffect, useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { suggestEvidence, type EvidenceCandidates } from '@/api/claims';

/** Typing pauses this long before the sources are searched. */
export const SEARCH_DELAY_MS = 250;

interface Candidates {
  /** What the last search found, or `null` before the first answer. */
  found: EvidenceCandidates | null;
  failed: boolean;
}

/** Passages that may be evidence: the claim's own words to begin with, then whatever is typed. */
export function useEvidenceCandidates(article: ArticleRef, claimId: string, query: string): Candidates {
  const [state, setState] = useState<Candidates>({ found: null, failed: false });
  const words = query.trim();

  useEffect(() => {
    let current = true;
    const search = () =>
      suggestEvidence(article, claimId, words === '' ? undefined : words).then(
        (found) => current && setState({ found, failed: false }),
        () => current && setState({ found: null, failed: true }),
      );
    if (words === '') {
      void search();
      return () => {
        current = false;
      };
    }
    const timer = setTimeout(() => void search(), SEARCH_DELAY_MS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [article, claimId, words]);

  return state;
}
