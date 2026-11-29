import { Button } from '@/ui/Button';

import { ClaimCounts } from './ClaimCounts';
import type { ProjectClaimsState } from './useProjectClaims';

const NOTE = 'Opinion, interpretation, quotations and figures of speech are not flagged.';

/** The factual claims by state: the top of the editor's left rail. */
export function ClaimsRail({ claims }: { claims: ProjectClaimsState }) {
  const total = Object.values(claims.counts).reduce((sum, count) => sum + count, 0);
  const untouched = total === 0 && claims.check.last === null;

  return (
    <section className="claims-rail" aria-labelledby="claims-rail-heading">
        <h2 id="claims-rail-heading" className="eyebrow">
          Factual claims
        </h2>
        {claims.loadFailed ? (
          <>
            <p className="muted">Claims could not be loaded.</p>
            <Button variant="quiet" size="sm" onClick={claims.reload}>
              Try again
            </Button>
          </>
        ) : null}
        {untouched ? (
          claims.loaded ? <p className="muted">No factual claims marked yet.</p> : null
        ) : (
          <>
            <ClaimCounts claims={claims} />
            <p className="claims-rail__note">{NOTE}</p>
          </>
        )}
    </section>
  );
}
