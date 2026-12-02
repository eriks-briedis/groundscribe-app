import { act, cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { claim, claimsState, fakeSaving } from '@/test/claims';
import { ARTICLE } from '@/test/projects';

import { CheckStatus } from './CheckStatus';
import { ClaimsRail } from './ClaimsRail';
import type { ArticleClaimsState } from './useArticleClaims';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

function Rail({ state }: { state: ArticleClaimsState }) {
  return (
    <>
      <ClaimsRail claims={state} />
      <CheckStatus claims={state} article={ARTICLE} />
    </>
  );
}

function show(state: ArticleClaimsState) {
  const { rerender } = render(<Rail state={state} />);
  return { rerender: (next: ArticleClaimsState) => rerender(<Rail state={next} />) };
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

const check = (extra: Partial<ArticleClaimsState['check']>) => ({ running: false, progress: null, last: null, error: null, waitUntil: null, ...extra });

describe('where checking stands', () => {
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

  it('links to the model calls of the check that ran, once there was one', () => {
    show(claimsState(MIXED, { checkJobId: null }));
    expect(screen.queryByRole('link', { name: 'Show model calls' })).not.toBeInTheDocument();
    cleanup();

    show(claimsState(MIXED, { checkJobId: 'job-check-3' }));

    expect(screen.getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', '/projects/p-1/model-calls?job=job-check-3&article=a-1');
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

  it('says there are no sources yet when none was read and nothing was marked by a check', () => {
    show(claimsState(MIXED, { hasReadySource: false, canCheck: false }));

    expect(screen.getByText('No sources yet. Add a source to check claims.')).toBeInTheDocument();
    expect(screen.queryByText(/Not checked yet/)).not.toBeInTheDocument();
  });

  it('says the claims were marked, at which revision, and that a source is needed to check them', () => {
    show(claimsState(MIXED, { hasReadySource: false, canCheck: false, check: check({ last: { ...LAST, proposed: 3 } }) }));

    expect(screen.getByText('Claims marked at revision 14. Add a source to check them.')).toBeInTheDocument();
  });

  it('does not say "revision null" when a check had no revision to name', () => {
    show(claimsState(MIXED, { hasReadySource: false, canCheck: false, check: check({ last: { ...LAST, revision_ordinal: null, proposed: 3 } }) }));

    expect(screen.getByText('Claims marked. Add a source to check them.')).toBeInTheDocument();
    expect(screen.queryByText(/null/)).not.toBeInTheDocument();
  });

  it('says only "Checked." for a check with no revision when sources are there', () => {
    show(claimsState(MIXED, { check: check({ last: { ...LAST, revision_ordinal: null } }) }));

    expect(screen.getByText('Checked. Checks run after you pause and never block typing.')).toBeInTheDocument();
  });

  it('waits for the text to be sent before the link to Settings leaves the editor', async () => {
    let sent: () => void = () => undefined;
    const saving = fakeSaving({ status: 'unsaved', saveBeforeLeaving: vi.fn(() => new Promise<void>((resolve) => (sent = resolve))) });
    show(claimsState(MIXED, { connection: 'none', canCheck: false, saving }));

    await userEvent.click(screen.getByRole('link', { name: 'Add one in Settings' }));

    expect(saving.saveBeforeLeaving).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('link', { name: 'Saving…' })).toHaveAttribute('aria-busy', 'true');
    await act(async () => sent());
  });
});

describe('when the claims could not be read', () => {
  it('says so, offers to try again, and shows no counts', async () => {
    const state = claimsState([], { loaded: false, loadFailed: true });
    show(state);

    expect(screen.getByText('Claims could not be loaded.')).toBeInTheDocument();
    expect(screen.queryByText('No factual claims marked yet.')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(state.reload).toHaveBeenCalledTimes(1);
  });

  it('says nothing about it when the list was read', () => {
    show(claimsState(MIXED));

    expect(screen.queryByText('Claims could not be loaded.')).not.toBeInTheDocument();
  });
});

describe('the Check now button', () => {
  it('asks for a check', async () => {
    const state = claimsState(MIXED);
    show(state);

    await userEvent.click(screen.getByRole('button', { name: 'Check now' }));

    expect(state.checkNow).toHaveBeenCalledTimes(1);
  });

  it('is disabled when there is no model connection', () => {
    show(claimsState(MIXED, { connection: 'none', canCheck: false }));

    expect(screen.getByRole('button', { name: 'Check now' })).toBeDisabled();
  });

  it('keeps the focus on the button that started a check, which only says it is unavailable while the check runs', async () => {
    const state = claimsState(MIXED);
    const { rerender } = show(state);
    const button = screen.getByRole('button', { name: 'Check now' });
    button.focus();

    rerender(claimsState(MIXED, { check: { running: true, progress: null, last: null, error: null, waitUntil: null } }));

    expect(button).toHaveFocus();
    expect(button).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(button);
    expect(state.checkNow).not.toHaveBeenCalled();
  });

  it('is enabled with a model connection and no source, because the check still marks the article\'s claims', async () => {
    const state = claimsState(MIXED, { hasReadySource: false, canCheck: false });
    show(state);

    await userEvent.click(screen.getByRole('button', { name: 'Check now' }));

    expect(state.checkNow).toHaveBeenCalledTimes(1);
  });

  it('says when to try again after being asked to slow down, counts down, and is enabled again', async () => {
    const state = claimsState(MIXED, { check: { running: false, progress: null, last: null, error: null, waitUntil: Date.now() + 3000 } });
    show(state);

    expect(screen.getByRole('timer')).toHaveTextContent('Try again in 3s');
    expect(screen.getByRole('button', { name: 'Check now' })).toHaveAttribute('aria-disabled', 'true');

    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(screen.getByRole('timer')).toHaveTextContent('Try again in 2s');

    await act(async () => void (await vi.advanceTimersByTimeAsync(2000)));
    expect(screen.queryByText(/Try again in/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Check now' })).not.toHaveAttribute('aria-disabled');
  });
});

describe('the button in the rail', () => {
  it('is the main action while claims wait for a check', () => {
    show(claimsState([claim({ state: 'needs_rechecking' })]));

    expect(screen.getByRole('button', { name: 'Check now' })).toHaveClass('button--primary');
  });

  it('is an ordinary button when nothing waits', () => {
    show(claimsState([claim({ state: 'evidence_linked' })]));

    expect(screen.getByRole('button', { name: 'Check now' })).toHaveClass('button--secondary');
    expect(screen.getByRole('button', { name: 'Check now' })).not.toHaveClass('button--primary');
  });
});
