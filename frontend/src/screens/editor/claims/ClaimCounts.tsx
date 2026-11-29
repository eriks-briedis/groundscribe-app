import type { ClaimStatus } from '@/api/claims';
import { Icon } from '@/ui/Icon';

import { RAIL_LABEL, RAIL_ORDER, STATUS_META } from './stateNames';
import type { ProjectClaimsState } from './useProjectClaims';

/** One row per state; pressing it goes to the next claim in that state. */
export function ClaimCounts({ claims }: { claims: ProjectClaimsState }) {
  const shown = RAIL_ORDER.filter((status) => status !== 'resolved' || claims.counts.resolved > 0);
  const current: ClaimStatus | null = claims.selected?.state ?? null;

  return (
    <ul className="claim-counts">
      {shown.map((status) => {
        const count = claims.counts[status];
        return (
          <li key={status}>
            <button
              type="button"
              className={`claim-counts__row claim-counts__row--${status}`}
              disabled={count === 0}
              aria-current={current === status ? 'true' : undefined}
              onClick={() => claims.jumpTo(status)}
            >
              <Icon name={STATUS_META[status].icon} size={16} />
              <span className="claim-counts__label">{RAIL_LABEL[status]}</span>
              <span className="claim-counts__count">{count}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
