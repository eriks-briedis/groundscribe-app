import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { claim, claimsState } from '@/test/claims';

import { CheckStatus } from './CheckStatus';
import { ClaimsRail } from './ClaimsRail';
import type { ProjectClaimsState } from './useProjectClaims';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

function show(state: ProjectClaimsState) {
  render(
    <>
      <ClaimsRail claims={state} />
      <CheckStatus claims={state} />
    </>,
  );
}

const MIXED = [
  claim({ id: 'c-1', state: 'evidence_linked' }),
  claim({ id: 'c-2', state: 'evidence_linked' }),
  claim({ id: 'c-3', state: 'needs_rechecking' }),
  claim({ id: 'c-4', state: 'unsupported' }),
  claim({ id: 'c-5', state: 'contradicted' }),
  claim({ id: 'c-6', state: 'unchecked' }),
];

const LAST = { finished_at: '2026-03-01T10:00:00Z', revision_ordinal: 14, checked: 6, proposed: 0, discarded: 0, error: null };

describe('the counts in the rail', () => {
  it('lists the five states in order, each with its word and count', () => {
    show(claimsState(MIXED));

    const rows = within(screen.getByRole('list')).getAllByRole('button');
    expect(rows.map((row) => row.textContent)).toEqual([
      'Evidence-linked2',
      'Needs rechecking1',
      'Potentially unsupported1',
      'Contradicted1',
      'Unchecked1',
    ]);
    expect(screen.getByText('Opinion, interpretation, quotations and figures of speech are not flagged.')).toBeInTheDocument();
  });

  it('gives each state its own icon', () => {
    show(claimsState(MIXED));

    const icons = within(screen.getByRole('list')).getAllByRole('button').map((row) => row.querySelector('svg')?.getAttribute('data-icon'));
    expect(icons).toEqual(['link', 'recheck', 'unsupported', 'contradicted', 'unchecked']);
  });

  it('adds a Resolved row only when something is resolved', () => {
    show(claimsState([...MIXED, claim({ id: 'c-7', state: 'resolved' })]));

    expect(screen.getByRole('button', { name: /^Resolved/ })).toHaveTextContent('Resolved1');
  });

  it('has no Resolved row when nothing is resolved', () => {
    show(claimsState(MIXED));

    expect(screen.queryByRole('button', { name: /^Resolved/ })).not.toBeInTheDocument();
  });

  it('disables a row whose count is zero', () => {
    show(claimsState([claim({ state: 'contradicted' })]));

    expect(screen.getByRole('button', { name: /^Evidence-linked/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /^Contradicted/ })).toBeEnabled();
  });

  it('goes to the next claim in a state when its row is pressed', async () => {
    const state = claimsState(MIXED);
    show(state);

    await userEvent.click(screen.getByRole('button', { name: /^Contradicted/ }));

    expect(state.jumpTo).toHaveBeenCalledWith('contradicted');
  });

  it('marks the row of the selected claim\'s state as the current one', () => {
    show(claimsState(MIXED, { selectedId: 'c-5' }));

    expect(screen.getByRole('button', { name: /^Contradicted/ })).toHaveAttribute('aria-current', 'true');
    expect(screen.getByRole('button', { name: /^Unchecked/ })).not.toHaveAttribute('aria-current');
  });

  it('says nothing is marked, and shows no rows, when there are no claims and nothing was checked', () => {
    show(claimsState([]));

    expect(screen.getByText('No factual claims marked yet.')).toBeInTheDocument();
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
    expect(screen.queryByText(/Opinion, interpretation/)).not.toBeInTheDocument();
  });

  it('shows the rows, all zero, when a check ran and found no claims', () => {
    show(claimsState([], { check: { running: false, progress: null, last: LAST, error: null, waitUntil: null } }));

    expect(screen.queryByText('No factual claims marked yet.')).not.toBeInTheDocument();
    expect(within(screen.getByRole('list')).getAllByRole('button')).toHaveLength(5);
  });
});

describe('where checking stands', () => {
  const check = (extra: Partial<ProjectClaimsState['check']>) => ({ running: false, progress: null, last: null, error: null, waitUntil: null, ...extra });

  it('says nothing was checked yet', () => {
    show(claimsState(MIXED));

    expect(screen.getByText('Not checked yet. Checks run after you pause and never block typing.')).toBeInTheDocument();
  });

  it('names the revision of the last check', () => {
    show(claimsState(MIXED, { check: check({ last: LAST }) }));

    expect(screen.getByText('Checked at revision 14. Checks run after you pause and never block typing.')).toBeInTheDocument();
  });

  it('shows a spinner, and how far a running check is when that is known', () => {
    show(claimsState(MIXED, { check: check({ running: true, progress: { done: 3, total: 8 } }) }));

    expect(screen.getByRole('status')).toHaveTextContent('Checking…');
    expect(screen.getByText('3 of 8')).toBeInTheDocument();
  });

  it('shows a running check without a count before there is one', () => {
    show(claimsState(MIXED, { check: check({ running: true }) }));

    expect(screen.getByRole('status')).toHaveTextContent('Checking…');
    expect(screen.queryByText(/^\d+ of \d+$/)).not.toBeInTheDocument();
  });

  it('shows the sentence of a check that failed, as a failure', () => {
    show(claimsState(MIXED, { check: check({ last: LAST, error: 'The check stopped: the model did not answer.' }) }));

    expect(screen.getByText('The check stopped: the model did not answer.')).toHaveClass('failure');
  });

  it('says checking needs a model connection and links to the settings for one', () => {
    show(claimsState(MIXED, { connection: 'none', canCheck: false }));

    expect(screen.getByText(/Checking needs a model connection\./)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Add one in Settings' })).toHaveAttribute('href', '/settings/model');
    expect(screen.queryByText(/Not checked yet/)).not.toBeInTheDocument();
  });

  it('says to add sources when there is none that was read', () => {
    show(claimsState(MIXED, { hasReadySource: false, canCheck: false }));

    expect(screen.getByText('Add sources to check claims against.')).toBeInTheDocument();
  });
});

describe('the Check now button', () => {
  it('asks for a check', async () => {
    const state = claimsState(MIXED);
    show(state);

    await userEvent.click(screen.getByRole('button', { name: 'Check now' }));

    expect(state.checkNow).toHaveBeenCalledTimes(1);
  });

  it.each<[string, Partial<ProjectClaimsState>]>([
    ['a check is running', { check: { running: true, progress: null, last: null, error: null, waitUntil: null } }],
    ['there is no model connection', { connection: 'none', canCheck: false }],
    ['there is no source that was read', { hasReadySource: false, canCheck: false }],
  ])('is disabled when %s', (_, change) => {
    show(claimsState(MIXED, change));

    expect(screen.getByRole('button', { name: 'Check now' })).toBeDisabled();
  });

  it('says when to try again after being asked to slow down, counts down, and is enabled again', async () => {
    const state = claimsState(MIXED, { check: { running: false, progress: null, last: null, error: null, waitUntil: Date.now() + 3000 } });
    show(state);

    expect(screen.getByRole('status')).toHaveTextContent('Try again in 3s');
    expect(screen.getByRole('button', { name: 'Check now' })).toBeDisabled();

    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(screen.getByRole('status')).toHaveTextContent('Try again in 2s');

    await act(async () => void (await vi.advanceTimersByTimeAsync(2000)));
    expect(screen.queryByText(/Try again in/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Check now' })).toBeEnabled();
  });
});
