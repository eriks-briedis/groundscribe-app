import type { ClaimStatus } from '@/api/claims';
import type { EditorClaimState } from '@/editor';
import { CLAIM_STATES, type ClaimState } from '@/ui/claimStates';
import type { IconName } from '@/ui/Icon';

/** The server names a state for the writer; the interface names the same state for its stylesheet. A resolved claim has no such name. */
export const CLAIM_STATE_OF: Record<Exclude<ClaimStatus, 'resolved'>, ClaimState> = {
  unchecked: 'unchecked',
  evidence_linked: 'evidence',
  needs_rechecking: 'recheck',
  unsupported: 'unsupported',
  contradicted: 'contradicted',
};

/** The editor draws a resolved claim as a state of its own. */
export const EDITOR_STATE: Record<ClaimStatus, EditorClaimState> = { ...CLAIM_STATE_OF, resolved: 'resolved' };

interface StatusMeta {
  label: string;
  icon: IconName;
}

/** The word and the icon for each state; a state is never shown by colour alone. */
export const STATUS_META: Record<ClaimStatus, StatusMeta> = {
  unchecked: CLAIM_STATES.unchecked,
  evidence_linked: CLAIM_STATES.evidence,
  needs_rechecking: CLAIM_STATES.recheck,
  unsupported: CLAIM_STATES.unsupported,
  contradicted: CLAIM_STATES.contradicted,
  resolved: { label: 'Resolved', icon: 'check' },
};

/** Findings first, in the order the left rail lists them. */
export const RAIL_ORDER: readonly ClaimStatus[] = [
  'evidence_linked',
  'needs_rechecking',
  'unsupported',
  'contradicted',
  'unchecked',
  'resolved',
];

/** Rows of the rail's counts: the label the mock-up uses beside each state. */
export const RAIL_LABEL: Record<ClaimStatus, string> = {
  unchecked: 'Unchecked',
  evidence_linked: 'Evidence-linked',
  needs_rechecking: 'Needs rechecking',
  unsupported: 'Potentially unsupported',
  contradicted: 'Contradicted',
  resolved: 'Resolved',
};
