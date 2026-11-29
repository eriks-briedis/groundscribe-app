import type { Claim, ClaimStatus } from '@/api/claims';

import { StatusBadge } from './StatusBadge';

const SENTENCE: Record<ClaimStatus, string> = {
  evidence_linked: 'A link shows where to look. It does not certify the claim.',
  contradicted: 'This compares the sentence with the supplied sources only. It does not say which of the two is true.',
  unsupported: 'This compares the sentence with the supplied sources only. It does not say which of the two is true.',
  needs_rechecking: 'It will be checked again after you pause, or press Recheck.',
  unchecked: 'Nothing has compared this sentence with your sources yet.',
  resolved: 'You decided to keep this as written.',
};

/** The sentence, its state, and what the server says about why. */
export function ClaimSummary({ claim }: { claim: Claim }) {
  return (
    <section className="claim-summary" aria-label="Selected claim">
      <h3 className="eyebrow">Selected claim</h3>
      <p className="claim-summary__text">{claim.text}</p>
      <StatusBadge status={claim.state} />
      {claim.reason ? <p>{claim.reason}</p> : null}
      <p className="muted">{SENTENCE[claim.state]}</p>
      {claim.state === 'resolved' && claim.resolution?.note ? <p>{claim.resolution.note}</p> : null}
    </section>
  );
}
