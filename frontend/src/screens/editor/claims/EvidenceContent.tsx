import type { ArticleRef } from '@/api/articles';
import type { Claim } from '@/api/claims';

import { RelativeTime } from '../../shared/RelativeTime';

import { ClaimActions } from './ClaimActions';
import { ClaimHistory } from './ClaimHistory';
import { ClaimSummary } from './ClaimSummary';
import { EvidenceCard } from './EvidenceCard';
import { useAction } from './useAction';
import { useClaimHistory } from './useClaimHistory';
import type { ArticleClaimsState } from './useArticleClaims';

interface EvidenceContentProps {
  article: ArticleRef;
  claim: Claim;
  claims: ArticleClaimsState;
}

function Checked({ claim }: { claim: Claim }) {
  return (
    <dl className="claim-facts">
      <dt>Checked</dt>
      <dd>
        {claim.checked_revision_ordinal === null || claim.checked_at === null ? (
          'Not yet'
        ) : (
          <>
            Draft revision {claim.checked_revision_ordinal}, <RelativeTime at={claim.checked_at} />
          </>
        )}
      </dd>
      <dt>Model</dt>
      <dd>{claim.checked_by ?? '—'}</dd>
    </dl>
  );
}

/** Everything about the selected claim: what was found, the passages, and what can be done. */
export function EvidenceContent({ article, claim, claims }: EvidenceContentProps) {
  const actions = useAction();
  const history = useClaimHistory(article, claim);

  return (
    <div className="evidence-content">
      <ClaimSummary claim={claim} />
      {claim.evidence.length === 0 ? (
        <p className="muted">No source passage is linked.</p>
      ) : (
        <ul className="evidence-cards">
          {claim.evidence.map((link) => (
            <EvidenceCard
              key={link.id}
              projectId={article.projectId}
              evidence={link}
              fromDraft={claims.draftSources.has(link.source.id)}
              saving={claims.saving}
              busy={actions.busy !== null}
              onRemove={() => void actions.run(`remove ${link.id}`, () => claims.removeLink(claim.id, link.id))}
            />
          ))}
        </ul>
      )}
      <Checked claim={claim} />
      <ClaimActions article={article} claim={claim} claims={claims} actions={actions} />
      {actions.error !== null ? <p className="failure" role="alert">{actions.error}</p> : null}
      <ClaimHistory events={history} />
    </div>
  );
}
