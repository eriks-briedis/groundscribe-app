/**
 * Small labels: a state, a count, a tag.
 *
 * Every badge has text. Colour and icon add to it and never stand in for it.
 */
import type { ReactNode } from 'react';

import { CLAIM_STATES, type ClaimState } from './claimStates';
import { Icon, type IconName } from './Icon';

import './Badge.css';

export type BadgeTone = 'neutral' | 'primary' | 'danger' | ClaimState;

/**
 * - `plain`: icon and coloured text, no box (finding counts in lists).
 * - `tint`: a filled chip (the selected claim's state).
 * - `outline`: a bordered pill (tags such as "Named").
 * - `pill`: a filled pill (markers such as "This session").
 */
export type BadgeVariant = 'plain' | 'tint' | 'outline' | 'pill';

export interface BadgeProps {
  children: ReactNode;
  tone?: BadgeTone;
  variant?: BadgeVariant;
  icon?: IconName;
  /** Small capitals, as on the "Optional" tag. */
  uppercase?: boolean;
  className?: string;
}

export function Badge({
  children,
  tone = 'neutral',
  variant = 'plain',
  icon,
  uppercase = false,
  className,
}: BadgeProps) {
  const classes = [
    'badge',
    `badge--${variant}`,
    `badge--${tone}`,
    uppercase ? 'badge--uppercase' : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <span className={classes}>
      {icon ? <Icon name={icon} size={variant === 'tint' ? 16 : 15} /> : null}
      {children}
    </span>
  );
}

export interface ClaimBadgeProps {
  state: ClaimState;
  variant?: 'plain' | 'tint';
  /** Replaces the state's own label, e.g. "1 contradicted". */
  children?: ReactNode;
}

/** A claim state with its icon and name. */
export function ClaimBadge({ state, variant = 'plain', children }: ClaimBadgeProps) {
  const meta = CLAIM_STATES[state];
  return (
    <Badge tone={state} variant={variant} icon={meta.icon}>
      {children ?? meta.label}
    </Badge>
  );
}

export type AccountStatus = 'active' | 'pending' | 'disabled';

const STATUS_ICON: Record<AccountStatus, IconName> = {
  active: 'dot-filled',
  pending: 'dot-open',
  disabled: 'dot-cross',
};

export interface StatusPillProps {
  status: AccountStatus;
  children: ReactNode;
}

/** A status with a shape that differs per state: solid dot, ring, cross. */
export function StatusPill({ status, children }: StatusPillProps) {
  return (
    <span className="status-pill" data-status={status}>
      <Icon name={STATUS_ICON[status]} size={10} />
      {children}
    </span>
  );
}

export interface CountBadgeProps {
  count: number;
  /** What is being counted, for screen readers: "comment 3". */
  label?: string;
  /** Marker yellow instead of ink. */
  tone?: 'ink' | 'marker';
}

/** A number in a circle: a comment's index in the text and in the panel. */
export function CountBadge({ count, label, tone = 'ink' }: CountBadgeProps) {
  return (
    <span className={`count-badge count-badge--${tone}`} aria-label={label}>
      {count}
    </span>
  );
}
