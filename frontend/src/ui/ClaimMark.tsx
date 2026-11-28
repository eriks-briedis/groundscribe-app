import type { ReactNode } from 'react';

import { CLAIM_STATES, type ClaimState } from './claimStates';
import { Icon } from './Icon';

export interface ClaimMarkProps {
  state: ClaimState;
  /** The claim open in the evidence panel gets a tinted background. */
  selected?: boolean;
  children: ReactNode;
}

/**
 * A marked claim in read-only prose.
 *
 * The underline style differs per state and the trailing icon names the state,
 * so the meaning survives without colour. Styles live in `styles/prose.css`.
 */
export function ClaimMark({ state, selected = false, children }: ClaimMarkProps) {
  const meta = CLAIM_STATES[state];
  return (
    <>
      <span className={`claim claim--${state}${selected ? ' claim--selected' : ''}`}>{children}</span>
      <Icon
        name={meta.icon}
        size={13}
        strokeWidth={2.4}
        label={meta.label}
        className={`claim-icon claim-icon--${state}`}
      />
    </>
  );
}
