import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import type { ResolutionReason } from '@/api/claims';
import { ApiError } from '@/api/client';
import { claim, claimsState, evidence } from '@/test/claims';

import { ResolveDialog } from './ResolveDialog';
import type { ArticleClaimsState } from './useArticleClaims';

const RERANKER = claim({
  id: 'c-1',
  text: 'The reranker was off for this run',
  state: 'contradicted',
  evidence: [
    evidence({
      source_revision_ordinal: 3,
      locator: { line_start: 16, line_end: 16 },
      quote: 'Reranker was on for this run.',
      segment_text: 'Reranker was on for this run.',
      stance: 'contradicts',
    }),
  ],
});

function open(overrides: Partial<ArticleClaimsState> = {}, subject = RERANKER) {
  const state = claimsState([subject], overrides);
  const onClose = vi.fn();
  render(<ResolveDialog claim={subject} claims={state} onClose={onClose} />);
  return { state, onClose };
}

const dialog = () => within(screen.getByRole('dialog', { name: 'Keep as written and resolve' }));
const resolve = () => dialog().getByRole('button', { name: 'Resolve finding' });

describe('the dialog', () => {
  it('shows the sentence, its state, and the first linked passage in a line', () => {
    open();

    expect(dialog().getByText('The reranker was off for this run')).toBeInTheDocument();
    expect(dialog().getByText('Contradicted')).toBeInTheDocument();
    expect(dialog().getByText('eval-run-notes.md · revision 3 · line 16: Reranker was on for this run.')).toBeInTheDocument();
  });

  it('shows the line of the passage without a quote when there is none', () => {
    open({}, { ...RERANKER, evidence: [evidence({ quote: null, locator: { line_start: 16, line_end: 16 } })] });

    expect(dialog().getByText('eval-run-notes.md · revision 1 · line 16')).toBeInTheDocument();
  });

  it('shows no line when nothing is linked', () => {
    open({}, { ...RERANKER, evidence: [] });

    expect(dialog().queryByText(/eval-run-notes/)).not.toBeInTheDocument();
  });

  it('offers the four reasons, none chosen, and cannot be confirmed before one is', async () => {
    const { state } = open();

    const reasons = dialog().getAllByRole('radio');
    expect(reasons.map((reason) => reason.closest('label')?.textContent)).toEqual([
      'The source is wrong or out of date',
      'I have evidence that I cannot add as a source',
      'This is my interpretation, not a factual claim',
      'Something else',
    ]);
    expect(reasons.some((reason) => (reason as HTMLInputElement).checked)).toBe(false);
    expect(resolve()).toHaveAttribute('aria-disabled', 'true');

    await userEvent.click(resolve());
    expect(state.resolve).not.toHaveBeenCalled();
  });

  it('says what resolving means', () => {
    open();

    expect(dialog().getByText('The finding is marked Resolved by you. It stays in the history with this note.')).toBeInTheDocument();
    expect(dialog().getByText('It opens again if the sentence or the source line changes.')).toBeInTheDocument();
    expect(dialog().getByText('Resolving is never required to save or export.')).toBeInTheDocument();
  });

  it('can be cancelled', async () => {
    const { state, onClose } = open();

    await userEvent.click(dialog().getByRole('button', { name: 'Cancel' }));

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(state.resolve).not.toHaveBeenCalled();
  });
});

describe('resolving', () => {
  it.each<[string, ResolutionReason]>([
    ['The source is wrong or out of date', 'source_wrong'],
    ['I have evidence that I cannot add as a source', 'evidence_elsewhere'],
    ['This is my interpretation, not a factual claim', 'interpretation'],
    ['Something else', 'other'],
  ])('keeps the sentence for "%s", with the note when there is one', async (label, reason) => {
    const { state, onClose } = open();
    await userEvent.click(dialog().getByRole('radio', { name: label }));
    await userEvent.type(dialog().getByLabelText('Note for the history'), 'The run config shows it.');

    await userEvent.click(resolve());

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(state.resolve).toHaveBeenCalledWith('c-1', reason, 'The run config shows it.');
  });

  it('sends no note when the field is empty', async () => {
    const { state } = open();
    await userEvent.click(dialog().getByRole('radio', { name: 'This is my interpretation, not a factual claim' }));

    await userEvent.click(resolve());

    await waitFor(() => expect(state.resolve).toHaveBeenCalledWith('c-1', 'interpretation', null));
  });

  it('shows the server\'s demand for a note when "Something else" has none, at the note, and stays open', async () => {
    const failure = new ApiError(422, 'Say what else made you keep it.', { field: 'note' });
    const { onClose } = open({ resolve: vi.fn(() => Promise.reject(failure)) });
    await userEvent.click(dialog().getByRole('radio', { name: 'Something else' }));

    await userEvent.click(resolve());

    expect(await dialog().findByLabelText('Note for the history')).toHaveAccessibleDescription('Say what else made you keep it.');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('says why a claim could not be resolved when the state does not allow it', async () => {
    const { onClose } = open({ resolve: vi.fn(() => Promise.reject(new ApiError(409, 'This claim is already resolved.'))) });
    await userEvent.click(dialog().getByRole('radio', { name: 'Something else' }));

    await userEvent.click(resolve());

    expect(await dialog().findByRole('alert')).toHaveTextContent('This claim is already resolved.');
    expect(onClose).not.toHaveBeenCalled();
  });
});
