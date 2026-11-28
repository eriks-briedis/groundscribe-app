import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Badge, ClaimBadge, CountBadge, StatusPill } from './Badge';
import { ClaimMark } from './ClaimMark';
import { CLAIM_STATES, CLAIM_STATE_ORDER } from './claimStates';

describe('Badge', () => {
  it('shows its text, with tone and variant as classes', () => {
    render(
      <Badge tone="primary" variant="pill">
        This session
      </Badge>,
    );

    expect(screen.getByText('This session')).toHaveClass('badge--pill', 'badge--primary');
  });

  it('keeps its icon decorative, because the text already says it', () => {
    render(<Badge icon="check">No open findings at the last check</Badge>);

    const badge = screen.getByText('No open findings at the last check');
    expect(badge.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });
});

describe('ClaimBadge', () => {
  it.each(CLAIM_STATE_ORDER)('names the %s state in words and gives it its own icon', (state) => {
    render(<ClaimBadge state={state} variant="tint" />);

    const badge = screen.getByText(CLAIM_STATES[state].label);
    expect(badge.querySelector('svg')).toHaveAttribute('data-icon', CLAIM_STATES[state].icon);
  });

  it('uses a different icon for every state', () => {
    const icons = CLAIM_STATE_ORDER.map((state) => CLAIM_STATES[state].icon);
    expect(new Set(icons).size).toBe(CLAIM_STATE_ORDER.length);
  });
});

describe('StatusPill', () => {
  it('pairs the status text with a shape that differs per status', () => {
    render(
      <>
        <StatusPill status="active">Active</StatusPill>
        <StatusPill status="pending">Created, setup link not used</StatusPill>
        <StatusPill status="disabled">Disabled</StatusPill>
      </>,
    );

    const icons = ['Active', 'Created, setup link not used', 'Disabled'].map((text) =>
      screen.getByText(text).querySelector('svg')?.getAttribute('data-icon'),
    );
    expect(icons).toEqual(['dot-filled', 'dot-open', 'dot-cross']);
  });
});

describe('CountBadge', () => {
  it('shows the number and can say what it counts', () => {
    render(<CountBadge count={3} label="Comment 3" />);

    expect(screen.getByLabelText('Comment 3')).toHaveTextContent('3');
  });
});

describe('ClaimMark', () => {
  it('marks the text with the state and names the state beside it', () => {
    render(
      <p>
        <ClaimMark state="contradicted" selected>
          9 of 10 tests passed
        </ClaimMark>
      </p>,
    );

    expect(screen.getByText('9 of 10 tests passed')).toHaveClass(
      'claim',
      'claim--contradicted',
      'claim--selected',
    );
    expect(screen.getByRole('img', { name: 'Contradicted' })).toBeInTheDocument();
  });
});
