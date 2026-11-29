import { useMemo } from 'react';

import { attachEvidence, removeEvidence, reopenClaim, resolveClaim, type NewEvidence, type ResolutionReason } from '@/api/claims';

export interface ClaimActions {
  /** Each throws the server's refusal, for the control that asked to say. */
  attach: (claimId: string, evidence: NewEvidence) => Promise<void>;
  removeLink: (claimId: string, evidenceId: string) => Promise<void>;
  resolve: (claimId: string, reason: ResolutionReason, note: string | null) => Promise<void>;
  reopen: (claimId: string) => Promise<void>;
}

/** What the writer can do to a claim; the list is read again after each, whether it worked or was refused. */
export function useClaimActions(projectId: string, refresh: () => Promise<void>): ClaimActions {
  return useMemo(() => {
    const changed = async (action: Promise<unknown>) => {
      try {
        await action;
      } finally {
        void refresh();
      }
    };
    return {
      attach: (claimId, evidence) => changed(attachEvidence(projectId, claimId, evidence)),
      removeLink: (claimId, evidenceId) => changed(removeEvidence(projectId, claimId, evidenceId)),
      resolve: (claimId, reason, note) => changed(resolveClaim(projectId, claimId, { reason, note })),
      reopen: (claimId) => changed(reopenClaim(projectId, claimId)),
    };
  }, [projectId, refresh]);
}
