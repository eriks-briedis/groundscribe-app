import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { EvidenceCandidates } from '@/api/claims';
import { ApiError } from '@/api/client';
import { fakeBackend, type RecordedRequest } from '@/test/backend';
import { claim, claimsState, fakeSaving } from '@/test/claims';
import { ARTICLE } from '@/test/projects';
import { linePassage } from '@/test/sources';

import { AttachEvidenceDialog } from './AttachEvidenceDialog';
import { SEARCH_DELAY_MS } from './useEvidenceCandidates';
import type { ArticleClaimsState } from './useArticleClaims';

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const LATENCY = claim({ id: 'c-1', text: 'Latency stayed under 200 ms at the 95th percentile', state: 'unsupported', reason: 'No passage was found.' });

const FOUND: EvidenceCandidates = {
  hits: [
    { source: { id: 's-1', name: 'eval-run-notes.md' }, revision_ordinal: 2, score: 0.9, segment: linePassage(4, 'p95, 184 ms.', 9) },
    { source: { id: 's-2', name: 'design-doc-v3.pdf' }, revision_ordinal: 1, score: 0.5, segment: { ...linePassage(1, 'Target: p95 latency under 200 ms.', 1), locator: { page: 9 } } },
  ],
  unreadable: [{ source: { id: 's-3', name: 'whiteboard-photo.png' }, revision_ordinal: 1 }],
};

function open(overrides: Partial<ArticleClaimsState> = {}, candidates: EvidenceCandidates | ((request: RecordedRequest) => EvidenceCandidates) = FOUND) {
  const backend = fakeBackend({ '/projects/p-1/articles/a-1/claims/c-1/candidates': candidates });
  const state = claimsState([LATENCY], overrides);
  const onClose = vi.fn();
  render(<AttachEvidenceDialog article={ARTICLE} claim={LATENCY} claims={state} onClose={onClose} />);
  return { backend, state, onClose };
}

const dialog = () => within(screen.getByRole('dialog', { name: 'Attach evidence' }));
const searches = (backend: ReturnType<typeof fakeBackend>) => backend.requests.filter((request) => request.path.endsWith('/candidates'));

describe('the suggestions', () => {
  it('shows the sentence and its state', () => {
    open();

    expect(dialog().getByText('Latency stayed under 200 ms at the 95th percentile')).toBeInTheDocument();
    expect(dialog().getByText('Potentially unsupported')).toBeInTheDocument();
  });

  it('starts from the claim\'s own words, with no query', async () => {
    const { backend } = open();

    await dialog().findByRole('group', { name: 'Passages that mention it' });

    expect(searches(backend)).toHaveLength(1);
    expect(searches(backend)[0]?.query.has('q')).toBe(false);
  });

  it('lists each passage with where it is and what it says, and the files that cannot be read after them', async () => {
    open();

    const group = await dialog().findByRole('group', { name: 'Passages that mention it' });
    const options = within(group).getAllByRole('radio');
    expect(options).toHaveLength(3);
    expect(within(group).getByText('eval-run-notes.md · line 9')).toBeInTheDocument();
    expect(within(group).getByText('p95, 184 ms.')).toBeInTheDocument();
    expect(within(group).getByText('design-doc-v3.pdf · page 9')).toBeInTheDocument();
    expect(within(group).getByText('whiteboard-photo.png · whole file')).toBeInTheDocument();
    expect(
      within(group).getByText('Not readable as text. Link it by hand with a note saying what it shows. It cannot be checked automatically.'),
    ).toBeInTheDocument();
    expect(options.map((option) => (option as HTMLInputElement).checked)).toEqual([false, false, false]);
  });

  it('says what to do when nothing mentions it', async () => {
    open({}, { hits: [], unreadable: [] });

    expect(await dialog().findByText('No passage mentions this. Try other words, or add a source.')).toBeInTheDocument();
  });

  it('searches for what is typed, once typing pauses', async () => {
    const { backend } = open();
    await dialog().findByRole('group', { name: 'Passages that mention it' });

    const typist = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await typist.type(dialog().getByRole('searchbox', { name: 'Find a passage in your sources' }), 'latency');
    // A search per keystroke would be seven requests; there is none until typing pauses.
    await act(async () => void (await vi.advanceTimersByTimeAsync(SEARCH_DELAY_MS - 100)));
    expect(searches(backend)).toHaveLength(1);
    await act(async () => void (await vi.advanceTimersByTimeAsync(200)));

    await waitFor(() => expect(searches(backend)).toHaveLength(2));
    expect(searches(backend)[1]?.query.get('q')).toBe('latency');
  });

  it('says when the sources could not be searched', async () => {
    fakeBackend({});
    render(<AttachEvidenceDialog article={ARTICLE} claim={LATENCY} claims={claimsState([LATENCY])} onClose={vi.fn()} />);

    expect(await dialog().findByText('The sources could not be searched. Try again.')).toBeInTheDocument();
  });

  it('leads to the Sources screen to add a source', () => {
    open();

    expect(dialog().getByRole('link', { name: 'Add a new source' })).toHaveAttribute('href', '/projects/p-1/sources');
  });

  it('lets the text be sent before it leaves for the Sources screen', async () => {
    const saving = fakeSaving({ status: 'unsaved' });
    open({ saving });

    await userEvent.click(dialog().getByRole('link', { name: 'Add a new source' }));

    expect(saving.saveBeforeLeaving).toHaveBeenCalledTimes(1);
  });

  it('explains that attaching does not mark the claim as supported', () => {
    open();

    expect(
      dialog().getByText(
        'Attaching links the passage to the sentence. It does not mark the claim as supported. The claim is checked again against the passage you pick, and the result may still be a finding.',
      ),
    ).toBeInTheDocument();
  });
});

describe('attaching a passage', () => {
  it('links the chosen passage without a quote, asks for a recheck, and closes', async () => {
    const { state, onClose } = open();
    await userEvent.click(await dialog().findByRole('radio', { name: /eval-run-notes\.md · line 9/ }));

    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(state.attach).toHaveBeenCalledWith('c-1', { source_id: 's-1', revision_ordinal: 2, segment_ordinal: 4 });
    expect(state.recheck).toHaveBeenCalledWith('c-1');
  });

  it('does not ask for a recheck when there is no model connection or no source that was read', async () => {
    const { state, onClose } = open({ connection: 'none', canCheck: false });
    await userEvent.click(await dialog().findByRole('radio', { name: /eval-run-notes\.md · line 9/ }));

    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(state.attach).toHaveBeenCalledTimes(1);
    expect(state.recheck).not.toHaveBeenCalled();
  });

  it('does nothing until a passage is chosen', async () => {
    const { state } = open();
    await dialog().findByRole('group', { name: 'Passages that mention it' });

    expect(dialog().getByRole('button', { name: 'Attach and recheck' })).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    expect(state.attach).not.toHaveBeenCalled();
  });

  it('stays open and says why when the server refuses', async () => {
    const attach = vi.fn(() => Promise.reject(new ApiError(409, 'This source was replaced. Search again.')));
    const { onClose, state } = open({ attach });
    await userEvent.click(await dialog().findByRole('radio', { name: /eval-run-notes\.md · line 9/ }));

    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    expect(await dialog().findByRole('alert')).toHaveTextContent('This source was replaced. Search again.');
    expect(onClose).not.toHaveBeenCalled();
    expect(state.recheck).not.toHaveBeenCalled();
  });

  it('can be cancelled', async () => {
    const { onClose, state } = open();

    await userEvent.click(dialog().getByRole('button', { name: 'Cancel' }));

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(state.attach).not.toHaveBeenCalled();
  });
});

describe('attaching a file that cannot be read', () => {
  const chooseFile = async () => userEvent.click(await dialog().findByRole('radio', { name: /whiteboard-photo\.png/ }));

  it('asks what it shows only once it is chosen', async () => {
    open();
    await dialog().findByRole('group', { name: 'Passages that mention it' });
    expect(dialog().queryByLabelText('What does it show?')).not.toBeInTheDocument();

    await chooseFile();

    expect(dialog().getByLabelText('What does it show?')).toBeInTheDocument();
  });

  it('needs the note before it can be attached', async () => {
    const { state } = open();
    await chooseFile();

    expect(dialog().getByRole('button', { name: 'Attach and recheck' })).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    expect(state.attach).not.toHaveBeenCalled();
  });

  it('links the whole file with the note', async () => {
    const { state, onClose } = open();
    await chooseFile();
    await userEvent.type(dialog().getByLabelText('What does it show?'), 'The results table, photographed.');

    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(state.attach).toHaveBeenCalledWith('c-1', {
      source_id: 's-3',
      revision_ordinal: 1,
      segment_ordinal: null,
      note: 'The results table, photographed.',
    });
  });

  it('shows the server\'s refusal of the note at the note', async () => {
    const failure = new ApiError(422, 'Say what the file shows.', { field: 'note' });
    open({ attach: vi.fn(() => Promise.reject(failure)) });
    await chooseFile();
    await userEvent.type(dialog().getByLabelText('What does it show?'), 'x');

    await userEvent.click(dialog().getByRole('button', { name: 'Attach and recheck' }));

    expect(await dialog().findByLabelText('What does it show?')).toHaveAccessibleDescription('Say what the file shows.');
  });
});
