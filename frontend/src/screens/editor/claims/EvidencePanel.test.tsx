import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Claim } from '@/api/claims';
import { ApiError } from '@/api/client';
import { fakeBackend, refusal } from '@/test/backend';
import { claim, claimEvent, claimsState, detail, evidence, fakeSaving } from '@/test/claims';
import { ARTICLE } from '@/test/projects';

import { EvidencePanel } from './EvidencePanel';
import type { ArticleClaimsState } from './useArticleClaims';

afterEach(() => vi.unstubAllGlobals());

const HISTORY = [
  claimEvent({ sequence: 1, revision_ordinal: 3, summary: 'Marked as a claim.' }),
  claimEvent({ sequence: 2, revision_ordinal: null, kind: 'evidence_attached', summary: 'You linked line 3 of eval-run-notes.md.' }),
  claimEvent({ sequence: 3, revision_ordinal: 14, kind: 'checked', actor: 'model', summary: 'Checked: supported by line 3.' }),
];

interface Shown {
  state: ArticleClaimsState;
  onClose: ReturnType<typeof vi.fn>;
}

/** The panel for `selected`, with the server answering its history. */
function show(selected: Claim, overrides: Partial<ArticleClaimsState> = {}, events = HISTORY): Shown {
  fakeBackend({ [`/projects/p-1/articles/a-1/claims/${selected.id}`]: detail(selected, events) });
  const state = claimsState([selected], { selectedId: selected.id, ...overrides });
  const onClose = vi.fn();
  render(<EvidencePanel article={ARTICLE} claim={selected} claims={state} onClose={onClose} />);
  return { state, onClose };
}

const panel = () => within(screen.getByRole('complementary', { name: 'Evidence' }));

describe('what the panel says about the claim', () => {
  it('shows the sentence, its state with an icon and word, and the server\'s reason', () => {
    show(claim({ state: 'contradicted', reason: 'The source reports 6 of 10 for this suite and run.', text: '9 of 10 tests passed' }));

    expect(panel().getByText('Selected claim')).toBeInTheDocument();
    expect(panel().getByText('9 of 10 tests passed')).toBeInTheDocument();
    expect(panel().getByText('Contradicted')).toBeInTheDocument();
    expect(document.querySelector('.badge [data-icon="contradicted"]')).toBeInTheDocument();
    expect(panel().getByText('The source reports 6 of 10 for this suite and run.')).toBeInTheDocument();
  });

  it.each([
    ['evidence_linked', 'Evidence-linked', 'A link shows where to look. It does not certify the claim.'],
    ['contradicted', 'Contradicted', 'This compares the sentence with the supplied sources only. It does not say which of the two is true.'],
    ['unsupported', 'Potentially unsupported', 'This compares the sentence with the supplied sources only. It does not say which of the two is true.'],
    ['needs_rechecking', 'Needs rechecking', 'It will be checked again after you pause, or press Recheck.'],
    ['unchecked', 'Unchecked', 'Nothing has compared this sentence with your sources yet.'],
    ['resolved', 'Resolved', 'You decided to keep this as written.'],
  ] as const)('says what a %s claim means in a fixed sentence', (state, word, sentence) => {
    show(claim({ state }));

    expect(panel().getByText(word)).toBeInTheDocument();
    expect(panel().getByText(sentence)).toBeInTheDocument();
  });

  it('does not say nothing has compared a sentence that a check read as not factual, until it changes', () => {
    const read = claim({
      state: 'unchecked',
      kind: 'opinion',
      reason: 'This reads as opinion or interpretation, so it was not checked against the sources.',
      checked_at: '2026-03-01T10:00:00Z',
      updated_at: '2026-03-01T09:00:00Z',
    });
    show(read);

    expect(panel().getByText('A check read this sentence and found nothing to compare with your sources. It is checked again if you change it.')).toBeInTheDocument();
    expect(panel().queryByText('Nothing has compared this sentence with your sources yet.')).not.toBeInTheDocument();
  });

  it('says again that nothing has compared a sentence that changed after the check read it as not factual', () => {
    show(claim({ state: 'unchecked', kind: 'opinion', checked_at: '2026-03-01T10:00:00Z', updated_at: '2026-03-01T11:00:00Z' }));

    expect(panel().getByText('Nothing has compared this sentence with your sources yet.')).toBeInTheDocument();
  });

  it('shows the note of a resolved claim', () => {
    show(claim({ state: 'resolved', resolution: { reason: 'source_wrong', note: 'The run config shows the reranker off.', resolved_at: '2026-03-01T10:00:00Z' } }));

    expect(panel().getByText('The run config shows the reranker off.')).toBeInTheDocument();
  });

  it('says no passage is linked when there is none', () => {
    show(claim({ evidence: [] }));

    expect(panel().getByText('No source passage is linked.')).toBeInTheDocument();
  });

  it('says when it was checked, against which draft revision, and by which model', () => {
    show(claim({ state: 'evidence_linked', checked_at: new Date(Date.now() - 3 * 3600_000).toISOString(), checked_revision_ordinal: 14, checked_by: 'example-model' }));

    expect(panel().getByText('Checked').nextElementSibling).toHaveTextContent('Draft revision 14, 3 hours ago');
    expect(panel().getByText('Model').nextElementSibling).toHaveTextContent('example-model');
  });

  it('says it was not checked yet, with no model', () => {
    show(claim());

    expect(panel().getByText('Checked').nextElementSibling).toHaveTextContent('Not yet');
    expect(panel().getByText('Model').nextElementSibling).toHaveTextContent('—');
  });
});

describe('a linked passage', () => {
  const linked = (overrides: Parameters<typeof evidence>[0] = {}) => claim({ state: 'evidence_linked', evidence: [evidence(overrides)] });

  it('shows where it is in monospace words: the source, its revision and the place', () => {
    show(linked({ source_revision_ordinal: 3, locator: { line_start: 14, line_end: 14 } }));

    expect(panel().getByText('eval-run-notes.md · revision 3 · line 14')).toBeInTheDocument();
  });

  it('shows the passage with the quote marked inside it', () => {
    show(linked());

    const mark = panel().getByText('6 of 10 tests passed', { selector: 'mark' });
    expect(mark.parentElement).toHaveTextContent('Suite: retrieval-v2. 6 of 10 tests passed.');
  });

  it('finds the quote even when the passage spaces it differently', () => {
    show(linked({ segment_text: 'Suite:  6 of\n10 tests passed.', quote: '6 of 10 tests passed' }));

    expect(panel().getByText(/6 of\s+10 tests passed/, { selector: 'mark' })).toBeInTheDocument();
  });

  it('shows the passage without a mark when the quote is not in it', () => {
    show(linked({ quote: 'nine of ten' }));

    expect(panel().getByText('Suite: retrieval-v2. 6 of 10 tests passed.')).toBeInTheDocument();
    expect(document.querySelector('mark')).toBeNull();
  });

  it.each([
    ['supports', 'Supports', 'check'],
    ['contradicts', 'Contradicts', 'contradicted'],
    ['cited', 'Linked by you, not checked', 'link'],
  ] as const)('says in words, with an icon, that it %s', (stance, word, icon) => {
    show(linked({ stance }));

    const line = panel().getByText(word);
    expect(line.querySelector(`[data-icon="${icon}"]`)).toBeInTheDocument();
  });

  it('shows the note of a link to a whole file, which has no passage', () => {
    show(
      linked({ source: { id: 's-9', name: 'whiteboard-photo.png' }, segment_ordinal: null, segment_text: null, quote: null, locator: null, locator_kind: 'none', note: 'A photo of the results table.', stance: 'cited' }),
    );

    expect(panel().getByText('whiteboard-photo.png · revision 1 · whole file')).toBeInTheDocument();
    expect(panel().getByText('A photo of the results table.')).toBeInTheDocument();
    expect(panel().getByRole('link', { name: 'Open the original' })).toHaveAttribute('href', '/projects/p-1/sources?source=s-9&rev=1');
  });

  it('warns that the passage changed in a later revision of the source', () => {
    show(linked({ stale: true }));

    expect(panel().getByText('This passage changed in a later revision of the source.')).toBeInTheDocument();
  });

  it('says so when the source is now an existing draft, which no longer counts as evidence', () => {
    show(linked({ stale: true, source: { id: 's-9', name: 'old-draft.md' } }), { draftSources: new Set(['s-9']) });

    expect(panel().getByText('This source is now marked as an existing draft, so it no longer counts as evidence.')).toBeInTheDocument();
    expect(panel().queryByText(/changed in a later revision/)).not.toBeInTheDocument();
  });

  it('keeps the passage warning for a stale link to a source that is still a source', () => {
    show(linked({ stale: true }), { draftSources: new Set(['s-other']) });

    expect(panel().getByText('This passage changed in a later revision of the source.')).toBeInTheDocument();
  });

  it('shows a link the writer made that a check has since read the way it shows a link the check made', () => {
    show(linked({ attached_by: 'author', stance: 'supports', quote: '6 of 10 tests passed' }));

    expect(panel().getByText('Linked by you. Supports the sentence.').querySelector('[data-icon="check"]')).toBeInTheDocument();
    expect(panel().getByText('6 of 10 tests passed', { selector: 'mark' })).toBeInTheDocument();
  });

  it('shows who linked a passage the check found to contradict the sentence', () => {
    show(linked({ attached_by: 'author', stance: 'contradicts' }));

    expect(panel().getByText('Linked by you. Disagrees with the sentence.').querySelector('[data-icon="contradicted"]')).toBeInTheDocument();
  });

  it('says "Linked by you" once for a link that has not been checked', () => {
    show(linked({ attached_by: 'author', stance: 'cited', quote: null }));

    expect(panel().getAllByText(/Linked by you/)).toHaveLength(1);
  });

  it('does not say the writer linked what a check found', () => {
    show(linked({ attached_by: 'model', stance: 'supports' }));

    expect(panel().queryByText(/Linked by you/)).not.toBeInTheDocument();
    expect(panel().getByText('Supports')).toBeInTheDocument();
  });

  it('lets the text be sent before the link to the original leaves the editor', async () => {
    let sent: () => void = () => undefined;
    const saving = fakeSaving({ status: 'saving', saveBeforeLeaving: vi.fn(() => new Promise<void>((resolve) => (sent = resolve))) });
    show(linked(), { saving });

    await userEvent.click(panel().getByRole('link', { name: 'Open the original at line 3' }));

    expect(saving.saveBeforeLeaving).toHaveBeenCalledTimes(1);
    expect(panel().getByRole('link', { name: 'Saving…' })).toBeInTheDocument();
    await act(async () => sent());
  });

  it('does not hold the link back when the text is saved', async () => {
    const saving = fakeSaving({ status: 'saved' });
    show(linked(), { saving });

    await userEvent.click(panel().getByRole('link', { name: 'Open the original at line 3' }));

    expect(saving.saveBeforeLeaving).not.toHaveBeenCalled();
  });

  it('does not warn when the passage is as it was', () => {
    show(linked());

    expect(panel().queryByText(/changed in a later revision/)).not.toBeInTheDocument();
  });

  it('links to the original in the Sources screen at the passage', () => {
    show(linked({ source: { id: 's-1', name: 'eval-run-notes.md' }, source_revision_ordinal: 3, segment_ordinal: 5, locator: { line_start: 14, line_end: 14 } }));

    expect(panel().getByRole('link', { name: 'Open the original at line 14' })).toHaveAttribute(
      'href',
      '/projects/p-1/sources?source=s-1&rev=3&at=5',
    );
  });

  it('removes the link without asking, and shows the button busy while that is going on', async () => {
    let finish: () => void = () => undefined;
    const removeLink = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    show(linked({ id: 'e-7' }), { removeLink });

    await userEvent.click(panel().getByRole('button', { name: 'Remove link' }));

    expect(removeLink).toHaveBeenCalledWith('c-1', 'e-7');
    expect(panel().getByRole('button', { name: 'Remove link' })).toHaveAttribute('aria-disabled', 'true');
    finish();
    await waitFor(() => expect(panel().getByRole('button', { name: 'Remove link' })).not.toHaveAttribute('aria-disabled', 'true'));
  });

  it('says why a link could not be removed', async () => {
    show(linked(), { removeLink: vi.fn(() => Promise.reject(new ApiError(404, 'No such link.'))) });

    await userEvent.click(panel().getByRole('button', { name: 'Remove link' }));

    expect(await panel().findByRole('alert')).toHaveTextContent('No such link.');
  });
});

describe('the actions', () => {
  it('always offers attaching evidence, which opens the dialog for it', async () => {
    fakeBackend({ '/projects/p-1/articles/a-1/claims/c-1/candidates': { hits: [], unreadable: [] } });
    show(claim({ state: 'resolved' }));

    await userEvent.click(panel().getByRole('button', { name: 'Attach evidence' }));

    expect(await screen.findByRole('dialog', { name: 'Attach evidence' })).toBeInTheDocument();
  });

  it('offers Recheck only when a connection and a source that was read exist', () => {
    const { state } = show(claim({ state: 'needs_rechecking' }));
    expect(panel().getByRole('button', { name: 'Recheck' })).toBeInTheDocument();
    expect(state.recheck).not.toHaveBeenCalled();
  });

  it.each<[string, Partial<ArticleClaimsState>]>([
    ['there is no model connection', { connection: 'none', canCheck: false }],
    ['there is no source that was read', { hasReadySource: false, canCheck: false }],
  ])('does not offer Recheck when %s', (_, change) => {
    show(claim({ state: 'needs_rechecking' }), change);

    expect(panel().queryByRole('button', { name: 'Recheck' })).not.toBeInTheDocument();
  });

  it('rechecks the claim, and is busy while the request is out', async () => {
    let finish: () => void = () => undefined;
    const recheck = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    show(claim({ state: 'needs_rechecking' }), { recheck });

    await userEvent.click(panel().getByRole('button', { name: 'Recheck' }));

    expect(recheck).toHaveBeenCalledWith('c-1');
    expect(panel().getByRole('button', { name: 'Recheck' })).toHaveAttribute('aria-disabled', 'true');
    finish();
    await waitFor(() => expect(panel().getByRole('button', { name: 'Recheck' })).not.toHaveAttribute('aria-disabled', 'true'));
  });

  it('says why a recheck failed', async () => {
    show(claim({ state: 'needs_rechecking' }), { recheck: vi.fn(() => Promise.reject(new ApiError(500, 'Broken.'))) });

    await userEvent.click(panel().getByRole('button', { name: 'Recheck' }));

    expect(await panel().findByRole('alert')).toHaveTextContent('Broken.');
  });

  it.each(['unchecked', 'needs_rechecking', 'unsupported', 'contradicted'] as const)('offers to keep a %s claim as written', async (state) => {
    fakeBackend({ '/projects/p-1/articles/a-1/claims/c-1': detail(claim({ state })) });
    show(claim({ state }));

    await userEvent.click(panel().getByRole('button', { name: 'Keep as written and resolve' }));

    expect(await screen.findByRole('dialog', { name: 'Keep as written and resolve' })).toBeInTheDocument();
    expect(panel().queryByRole('button', { name: 'Reopen' })).not.toBeInTheDocument();
  });

  it('does not offer to keep an evidence-linked claim as written', () => {
    show(claim({ state: 'evidence_linked' }));

    expect(panel().queryByRole('button', { name: 'Keep as written and resolve' })).not.toBeInTheDocument();
  });

  it('offers to reopen a resolved claim, and does', async () => {
    const { state } = show(claim({ state: 'resolved' }));

    await userEvent.click(panel().getByRole('button', { name: 'Reopen' }));

    expect(state.reopen).toHaveBeenCalledWith('c-1');
    expect(panel().queryByRole('button', { name: 'Keep as written and resolve' })).not.toBeInTheDocument();
  });

  it('says why a claim could not be reopened', async () => {
    show(claim({ state: 'resolved' }), { reopen: vi.fn(() => Promise.reject(new ApiError(409, 'Not resolved.'))) });

    await userEvent.click(panel().getByRole('button', { name: 'Reopen' }));

    expect(await panel().findByRole('alert')).toHaveTextContent('Not resolved.');
  });

  it('takes the mark out of the article, without asking, when the sentence is not a factual claim', async () => {
    const { state } = show(claim());

    await userEvent.click(panel().getByRole('button', { name: 'Not a factual claim' }));

    expect(state.unmark).toHaveBeenCalledWith('c-1');
  });
});

describe('the history', () => {
  it('lists what happened, oldest first, each with its revision or a dash and the server\'s sentence', async () => {
    show(claim());

    const items = await panel().findAllByRole('listitem');
    const history = items.filter((item) => item.querySelector('.claim-history__revision'));
    expect(history.map((item) => item.textContent)).toEqual([
      'rev 3Marked as a claim.',
      '—You linked line 3 of eval-run-notes.md.',
      'rev 14Checked: supported by line 3.',
    ]);
  });

  it('is read again when the claim has changed', async () => {
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/claims/c-1': detail(claim(), HISTORY) });
    const state = claimsState([claim()]);
    const { rerender } = render(<EvidencePanel article={ARTICLE} claim={claim()} claims={state} onClose={vi.fn()} />);
    await panel().findByText('Marked as a claim.');

    rerender(<EvidencePanel article={ARTICLE} claim={claim({ evidence: [evidence()] })} claims={state} onClose={vi.fn()} />);

    await waitFor(() => expect(backend.requests.filter((request) => request.path === '/projects/p-1/articles/a-1/claims/c-1')).toHaveLength(2));
  });

  it('leaves the panel as it is when the history cannot be read', async () => {
    fakeBackend({ '/projects/p-1/articles/a-1/claims/c-1': () => refusal(500, 'Broken.') });
    render(<EvidencePanel article={ARTICLE} claim={claim()} claims={claimsState([claim()])} onClose={vi.fn()} />);

    expect(await panel().findByText('Selected claim')).toBeInTheDocument();
    expect(panel().queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('closing the panel', () => {
  it('closes with its button', async () => {
    const { onClose } = show(claim());

    await userEvent.click(panel().getByRole('button', { name: 'Close evidence' }));

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes with Escape while focus is inside it', async () => {
    const { onClose } = show(claim());
    panel().getByRole('button', { name: 'Attach evidence' }).focus();

    await userEvent.keyboard('{Escape}');

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('keeps Escape for a dialog that is open over it', async () => {
    fakeBackend({ '/projects/p-1/articles/a-1/claims/c-1': detail(claim()), '/projects/p-1/articles/a-1/claims/c-1/candidates': { hits: [], unreadable: [] } });
    const state = claimsState([claim()]);
    const onClose = vi.fn();
    render(<EvidencePanel article={ARTICLE} claim={claim()} claims={state} onClose={onClose} />);
    await userEvent.click(panel().getByRole('button', { name: 'Attach evidence' }));
    await screen.findByRole('dialog', { name: 'Attach evidence' });

    await userEvent.keyboard('{Escape}');

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
});
