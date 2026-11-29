import type { Claim } from '@/api/claims';
import { Dialog } from '@/ui/Dialog';

import { EvidenceContent } from './EvidenceContent';
import type { ProjectClaimsState } from './useProjectClaims';

interface EvidenceDialogProps {
  projectId: string;
  claim: Claim;
  claims: ProjectClaimsState;
  onClose: () => void;
}

/** The evidence for the selected claim where the window has no room for a column beside the article. */
export function EvidenceDialog({ projectId, claim, claims, onClose }: EvidenceDialogProps) {
  return (
    <Dialog open onClose={onClose} title="Evidence" width={520} closeButton>
      <EvidenceContent key={claim.id} projectId={projectId} claim={claim} claims={claims} />
    </Dialog>
  );
}
