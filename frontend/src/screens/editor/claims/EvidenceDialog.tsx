import type { ArticleRef } from '@/api/articles';
import type { Claim } from '@/api/claims';
import { Dialog } from '@/ui/Dialog';

import { EvidenceContent } from './EvidenceContent';
import type { ArticleClaimsState } from './useArticleClaims';

interface EvidenceDialogProps {
  article: ArticleRef;
  claim: Claim;
  claims: ArticleClaimsState;
  onClose: () => void;
}

/** The evidence for the selected claim where the window has no room for a column beside the article. */
export function EvidenceDialog({ article, claim, claims, onClose }: EvidenceDialogProps) {
  return (
    <Dialog open onClose={onClose} title="Evidence" width={520} closeButton>
      <EvidenceContent key={claim.id} article={article} claim={claim} claims={claims} />
    </Dialog>
  );
}
