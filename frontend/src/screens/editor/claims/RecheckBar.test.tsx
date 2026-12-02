import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { claim, claimsState } from '@/test/claims';

import { RecheckBar } from './RecheckBar';
import type { ArticleClaimsState } from './useArticleClaims';
import { OUTCOME_SHOWN_MS } from './useRecheckBar';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

const STALE = claim({ id: 'c-1', state: 'needs_rechecking' });
const STALE_TOO = claim({ id: 'c-2', state: 'needs_rechecking' });
const LINKED = claim({ id: 'c-3', state: 'evidence_linked' });
const LAST = { finished_at: '2026-03-01T10:00:00Z', revision_ordinal: 14, checked: 2, proposed: 0, discarded: 0, error: null };
const IDLE = { running: false, progress: null, last: null, error: null, waitUntil: null };

function Screen({ state }: { state: ArticleClaimsState }) {
  return (
    <main>
      <RecheckBar claims={state} />
    </main>
  );
}

function show(state: ArticleClaimsState) {
  const view = render(<Screen state={state} />);
  return { update: (next: ArticleClaimsState) => view.rerender(<Screen state={next} />) };
}

const bar = () => document.querySelector('.recheck-bar');
const announcement = () => document.querySelector('[role="status"].visually-hidden');

describe('the recheck bar', () => {
  it('is not there while nothing is waiting, and says nothing', () => {
    show(claimsState([LINKED]));

    expect(bar()).toBeNull();
    expect(announcement()).toBeEmptyDOMElement();
  });

  it('is not there with no source to check against', () => {
    show(claimsState([STALE], { hasReadySource: false, waiting: { ids: [], recheck: 0, edited: 0, unchecked: 0 } }));

    expect(bar()).toBeNull();
  });

  it('says how many claims need rechecking, with a main button to check them, and is announced once', () => {
    show(claimsState([STALE, STALE_TOO]));

    expect(bar()).toHaveTextContent('2 claims need rechecking.');
    expect(within(bar() as HTMLElement).getByRole('button', { name: 'Check now' })).toHaveClass('button--primary');
    expect(announcement()).toHaveTextContent('2 claims need rechecking.');
  });

  it('starts a check from the button', async () => {
    const state = claimsState([STALE]);
    show(state);

    await userEvent.click(screen.getByRole('button', { name: 'Check now' }));

    expect(state.checkNow).toHaveBeenCalledTimes(1);
  });

  it('does not take the focus when it appears', () => {
    const view = show(claimsState([LINKED]));

    view.update(claimsState([LINKED, STALE]));

    expect(bar()).not.toBeNull();
    expect(document.body).toHaveFocus();
  });

  it('keeps its announcement while the count moves, and says the new one only when it comes back', async () => {
    const view = show(claimsState([STALE]));
    expect(announcement()).toHaveTextContent('1 claim needs rechecking.');

    view.update(claimsState([STALE, STALE_TOO]));

    expect(bar()).toHaveTextContent('2 claims need rechecking.');
    expect(announcement()).toHaveTextContent('1 claim needs rechecking.');
  });

  it('can be dismissed, stays away while the same claims wait, and returns when the set changes', async () => {
    const view = show(claimsState([STALE]));

    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(bar()).toBeNull();

    view.update(claimsState([STALE]));
    expect(bar()).toBeNull();

    view.update(claimsState([STALE, STALE_TOO]));
    expect(bar()).toHaveTextContent('2 claims need rechecking.');
  });

  it('returns for the same claim after nothing was waiting in between', async () => {
    const view = show(claimsState([STALE]));
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));

    view.update(claimsState([LINKED]));
    view.update(claimsState([STALE]));

    expect(bar()).not.toBeNull();
  });

  it('gives the focus to the main region when it is dismissed from the keyboard, as a banner does', async () => {
    show(claimsState([STALE]));
    screen.getByRole('button', { name: 'Dismiss' }).focus();

    await userEvent.keyboard('{Enter}');

    expect(screen.getByRole('main')).toHaveFocus();
  });

  it('shows how far a check has got, and announces only that it is checking', () => {
    const state = claimsState([STALE], { check: { ...IDLE, running: true, progress: { done: 2, total: 5 } } });
    show(state);

    expect(bar()).toHaveTextContent('Checking…2 of 5');
    expect(screen.getByText('2 of 5')).toHaveAttribute('aria-hidden', 'true');
    expect(announcement()).toHaveTextContent(/^Checking…$/);
    // Waiting rather than disabled, so that the button keeps the focus.
    expect(screen.getByRole('button', { name: 'Check now' })).toHaveAttribute('aria-disabled', 'true');
    expect(screen.queryByRole('button', { name: 'Dismiss' })).not.toBeInTheDocument();
  });

  it('says how the check ended once the list has caught up, and goes after a few seconds', () => {
    const running = claimsState([STALE], { check: { ...IDLE, running: true, progress: { done: 1, total: 1 } } });
    const view = show(running);

    // The job is over, but the list still holds the old results.
    view.update(claimsState([STALE], { check: IDLE }));
    expect(bar()).not.toHaveTextContent('Checked.');

    const counts = { unchecked: 0, evidence_linked: 2, needs_rechecking: 0, unsupported: 0, contradicted: 1, resolved: 0 };
    view.update(claimsState([LINKED], { counts, check: { ...IDLE, last: LAST } }));
    expect(bar()).toHaveTextContent('Checked. 1 contradicted, 2 linked.');
    expect(announcement()).toHaveTextContent('Checked. 1 contradicted, 2 linked.');
    expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();

    act(() => void vi.advanceTimersByTime(OUTCOME_SHOWN_MS));
    expect(bar()).toBeNull();
  });

  it('does not say "Checked." for a check that stopped, and shows the reason with what is still waiting', () => {
    const view = show(claimsState([STALE], { check: { ...IDLE, running: true } }));

    view.update(claimsState([STALE], { check: { ...IDLE, last: LAST, error: 'The model refused the request.' } }));

    expect(bar()).toHaveTextContent('1 claim needs rechecking.');
    expect(bar()).toHaveTextContent('The model refused the request.');
    expect(bar()).not.toHaveTextContent('Checked.');
  });

  it('says that checking needs a model connection, with the way to Settings, and offers no button', () => {
    show(claimsState([STALE], { connection: 'none' }));

    expect(bar()).toHaveTextContent('1 claim needs rechecking.');
    expect(within(bar() as HTMLElement).getByText(/Checking needs a model connection\./)).toBeInTheDocument();
    expect(within(bar() as HTMLElement).getByRole('link', { name: 'Add one in Settings' })).toHaveAttribute('href', '/settings/model');
    expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();
  });

  it('tells when the last check left results out, in the one place', () => {
    show(claimsState([STALE], { notice: { discarded: 2 } }));

    expect(bar()).toHaveTextContent('1 claim needs rechecking. Some results of the last check were not used because the article or its sources changed while it ran.');
  });

  it('says that the check has to wait its turn', () => {
    show(claimsState([STALE], { check: { ...IDLE, waitUntil: Date.now() + 30_000 } }));

    expect(screen.getByRole('timer')).toHaveTextContent('Try again in 30s');
    expect(screen.getByRole('button', { name: 'Check now' })).toHaveAttribute('aria-disabled', 'true');
  });
});
