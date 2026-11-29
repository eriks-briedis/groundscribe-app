import type { ClaimStatus } from '@/api/claims';
import { Badge, ClaimBadge } from '@/ui/Badge';

import { CLAIM_STATE_OF, STATUS_META } from './stateNames';

/** A claim's state with its icon and word; a resolved claim has no claim badge of its own. */
export function StatusBadge({ status, variant = 'tint' }: { status: ClaimStatus; variant?: 'plain' | 'tint' }) {
  if (status === 'resolved') {
    return (
      <Badge tone="neutral" variant={variant} icon={STATUS_META.resolved.icon}>
        {STATUS_META.resolved.label}
      </Badge>
    );
  }
  return <ClaimBadge state={CLAIM_STATE_OF[status]} variant={variant} />;
}
