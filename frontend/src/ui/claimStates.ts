import type { IconName } from './Icon';

/** The five states a factual claim can be in. */
export type ClaimState = 'evidence' | 'recheck' | 'unsupported' | 'contradicted' | 'unchecked';

export interface ClaimStateMeta {
  label: string;
  icon: IconName;
}

export const CLAIM_STATES: Record<ClaimState, ClaimStateMeta> = {
  evidence: { label: 'Evidence-linked', icon: 'link' },
  recheck: { label: 'Needs rechecking', icon: 'recheck' },
  unsupported: { label: 'Potentially unsupported', icon: 'unsupported' },
  contradicted: { label: 'Contradicted', icon: 'contradicted' },
  unchecked: { label: 'Unchecked', icon: 'unchecked' },
};

export const CLAIM_STATE_ORDER: readonly ClaimState[] = [
  'evidence',
  'recheck',
  'unsupported',
  'contradicted',
  'unchecked',
];
