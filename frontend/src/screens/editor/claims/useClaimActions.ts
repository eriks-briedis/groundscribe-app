import { useMemo } from 'react';

import type { ArticleRef } from '@/api/articles';
import { attachEvidence, removeEvidence, reopenClaim, resolveClaim, type NewEvidence, type ResolutionReason } from '@/api/claims';

export interface ClaimActions {
  /** Each throws the server's refusal, for the control that asked to say. */
  attach: (claimId: string, evidence: NewEvidence) => Promise<void>;
  removeLink: (claimId: string, evidenceId: string) => Promise<void>;
  resolve: (claimId: string, reason: ResolutionReason, note: string | null) => Promise<void>;
  reopen: (claimId: string) => Promise<void>;
}

/** What the writer can do to a claim; the list is read again after each, whether it worked or was refused. */
export function useClaimActions(article: ArticleRef, refresh: () => Promise<void>): ClaimActions {
  return useMemo(() => {
    const changed = async (action: Promise<unknown>) => {
      try {
        await action;
      } finally {
        void refresh();
      }
    };
    return {
      attach: (claimId, evidence) => changed(attachEvidence(article, claimId, evidence)),
      removeLink: (claimId, evidenceId) => changed(removeEvidence(article, claimId, evidenceId)),
      resolve: (claimId, reason, note) => changed(resolveClaim(article, claimId, { reason, note })),
      reopen: (claimId) => changed(reopenClaim(article, claimId)),
    };
  }, [article, refresh]);
}
