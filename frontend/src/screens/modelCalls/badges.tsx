import type { CallOutcome, OperationStatus } from '@/api/traces';
import { Badge, type BadgeTone } from '@/ui/Badge';
import type { IconName } from '@/ui/Icon';

import { OUTCOME_NAMES, STATUS_NAMES } from './words';

const STATUS_LOOK: Record<OperationStatus, { tone: BadgeTone; icon: IconName }> = {
  running: { tone: 'primary', icon: 'dot-open' },
  succeeded: { tone: 'neutral', icon: 'check' },
  failed: { tone: 'danger', icon: 'warning' },
  cancelled: { tone: 'neutral', icon: 'dot-cross' },
};

/** How an operation stands, in a word with a shape beside it. */
export function StatusBadge({ status }: { status: OperationStatus }) {
  const { tone, icon } = STATUS_LOOK[status];
  return (
    <Badge tone={tone} icon={icon}>
      {STATUS_NAMES[status]}
    </Badge>
  );
}

/** How a call ended. */
export function OutcomeBadge({ outcome }: { outcome: CallOutcome }) {
  if (outcome === 'accepted') return <Badge icon="check">{OUTCOME_NAMES[outcome]}</Badge>;
  if (outcome === 'cancelled') return <Badge icon="dot-cross">{OUTCOME_NAMES[outcome]}</Badge>;
  return (
    <Badge tone="danger" icon="warning">
      {OUTCOME_NAMES[outcome]}
    </Badge>
  );
}
