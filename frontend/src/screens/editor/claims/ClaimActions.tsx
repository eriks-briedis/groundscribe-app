import { useState } from 'react';

import type { Claim, ClaimStatus } from '@/api/claims';
import { Button } from '@/ui/Button';

import { AttachEvidenceDialog } from './AttachEvidenceDialog';
import { ResolveDialog } from './ResolveDialog';
import type { Actions } from './useAction';
import type { ProjectClaimsState } from './useProjectClaims';

const RESOLVABLE: readonly ClaimStatus[] = ['unchecked', 'needs_rechecking', 'unsupported', 'contradicted'];

interface ClaimActionsProps {
  projectId: string;
  claim: Claim;
  claims: ProjectClaimsState;
  actions: Actions;
}

/** What the writer can do about the selected claim. None of it is needed to save or export. */
export function ClaimActions({ projectId, claim, claims, actions }: ClaimActionsProps) {
  const [dialog, setDialog] = useState<'attach' | 'resolve' | null>(null);
  const { busy, run } = actions;
  const close = () => setDialog(null);
  const canRecheck = claims.canCheck;

  return (
    <div className="claim-actions">
      <div className="claim-actions__row">
        <Button onClick={() => setDialog('attach')}>Attach evidence</Button>
        {canRecheck ? (
          <Button aria-disabled={busy !== null || claims.check.running} onClick={() => void run('recheck', () => claims.recheck(claim.id))}>
            Recheck
          </Button>
        ) : null}
        {RESOLVABLE.includes(claim.state) ? <Button onClick={() => setDialog('resolve')}>Keep as written and resolve</Button> : null}
        {claim.state === 'resolved' ? (
          <Button aria-disabled={busy !== null} onClick={() => void run('reopen', () => claims.reopen(claim.id))}>
            Reopen
          </Button>
        ) : null}
      </div>
      <Button variant="quiet" className="claim-actions__unmark" onClick={() => claims.unmark(claim.id)}>
        Not a factual claim
      </Button>
      {dialog === 'attach' ? <AttachEvidenceDialog projectId={projectId} claim={claim} claims={claims} onClose={close} /> : null}
      {dialog === 'resolve' ? <ResolveDialog claim={claim} claims={claims} onClose={close} /> : null}
    </div>
  );
}
