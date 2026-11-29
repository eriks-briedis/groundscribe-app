import type { KeyboardEvent } from 'react';

import type { Claim } from '@/api/claims';
import { IconButton } from '@/ui/IconButton';

import { EvidenceContent } from './EvidenceContent';
import type { ProjectClaimsState } from './useProjectClaims';

interface EvidencePanelProps {
  projectId: string;
  claim: Claim;
  claims: ProjectClaimsState;
  onClose: () => void;
}

/** The column beside the article for the selected claim; Escape closes it while focus is inside. */
export function EvidencePanel({ projectId, claim, claims, onClose }: EvidencePanelProps) {
  const closeOnEscape = (event: KeyboardEvent) => {
    if (event.key === 'Escape') onClose();
  };

  return (
    <aside className="evidence-panel" aria-label="Evidence" onKeyDown={closeOnEscape}>
      <header className="evidence-panel__head">
        <h2>Evidence</h2>
        <IconButton icon="close" label="Close evidence" onClick={onClose} />
      </header>
      <EvidenceContent key={claim.id} projectId={projectId} claim={claim} claims={claims} />
    </aside>
  );
}
