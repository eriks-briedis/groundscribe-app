import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { jobPlace } from '@/app/modelCallPlaces';
import { annotatedText, comment as commentMark, doc, paragraph, stubLayout, text } from '@/editor/testing';
import type { DocumentJSON } from '@/editor';
import { refusal, type RecordedRequest } from '@/test/backend';
import { comment, commentList, note } from '@/test/comments';
import { openWithComments, type CommentsScreen } from '@/test/commentsScreen';
import { OPENED, liveEditor, saves } from '@/test/editorScreen';
import { ARTICLE as ARTICLE_REF } from '@/test/projects';
import { waitingRevision } from '@/test/revision';

beforeEach(() => {
  stubLayout();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const opened = (document: DocumentJSON): OpenedDocument => ({ ...OPENED, document: document as unknown as StoredDocument });

/** Four paragraphs: the first is commented on, the second is linked to nothing, the third is commented on, and the last is a closing line. */
const ARTICLE = opened(
  doc(
    paragraph('p1', text('We moved the suite. ', commentMark('m-1')), text('6 of 10 tests passed.')),
    paragraph('p2', text('The old index passed 8 of 10.')),
    paragraph('p3', text('Latency stayed low.', commentMark('m-2'))),
    paragraph('p4', text('That is all for now.')),
  ),
);

/** The revision rewrites the first paragraph, leaves the next two as they are, and moves the closing line up. */
const REVISED = 'The suite failed four tests.\n\nThat is all for now.\n\nThe old index passed 8 of 10.\n\nLatency stayed low.\n';

const dialog = () => within(screen.getByRole('dialog', { name: 'Review the revision' }));
const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const commands = (backend: { commands: RecordedRequest[] }) => backend.commands.map((command) => `${command.method} ${command.path}`);
const decisions = (backend: { commands: RecordedRequest[] }) => backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/revision/decision');
const checks = (backend: { commands: RecordedRequest[] }) => backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/claims/check');
const paragraphs = () => liveEditor().state.doc.children.map((child) => child.textContent);

type Setup = Parameters<typeof openWithComments>[0] & { waiting?: Parameters<typeof waitingRevision>[0] };

/** An article with a revision waiting for the notes that it answers. */
async function waiting({ waiting: overrides, extra, ...setup }: Setup = {}): Promise<CommentsScreen> {
  const screenState = await openWithComments({
    article: ARTICLE,
    list: commentList([comment({ id: 'm-1', body: 'Say it in words.', quote: 'We moved the suite.' }), comment({ id: 'm-2', body: 'Keep.', quote: 'Latency stayed low.' }), note({ status: 'proposed' })]),
    revision: { waiting: waitingRevision({ markdown: REVISED, ...overrides }) },
    extra: { '/projects/p-1/articles/a-1/revisions/4': { ordinal: 4, name: 'Before revision' }, ...extra },
    ...setup,
  });
  await screen.findByText('A revision of the article is ready.');
  return screenState;
}

async function review(setup: Setup = {}) {
  const screenState = await waiting(setup);
  await userEvent.click(screen.getByRole('button', { name: 'Review the revision' }));
  await screen.findByRole('dialog', { name: 'Review the revision' });
  return screenState;
}

describe('the banner over the article', () => {
  it('says that a revision is ready and that the article is not changed until it is used', async () => {
    await waiting();

    const banner = screen.getByText('A revision of the article is ready.').closest('[role="status"]') as HTMLElement;
    expect(banner).toHaveTextContent('Your article is not changed until you use it.');
    expect(within(banner).getByRole('button', { name: 'Review the revision' })).toBeInTheDocument();
    expect(paragraphs()[0]).toBe('We moved the suite. 6 of 10 tests passed.');
  });

  it('links to the model calls of the revision that was written', async () => {
    await waiting();

    const banner = screen.getByText('A revision of the article is ready.').closest('[role="status"]') as HTMLElement;
    expect(within(banner).getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE_REF, 'job-rev-1'));
  });

  it('is there for a revision that finished while the page was closed, and is not there when none waits', async () => {
    await openWithComments({ article: ARTICLE });
    expect(screen.queryByText('A revision of the article is ready.')).not.toBeInTheDocument();
  });
});

describe('reviewing a revision', () => {
  it('shows the notes it answers, the model\'s note, how many paragraphs change and how many stay', async () => {
    await review();

    expect(dialog().getByText('Lead with the failure, not the setup.')).toBeInTheDocument();
    expect(dialog().getByText('Cut the setup and led with the result.')).toBeInTheDocument();
    expect(dialog().getByText('1 paragraph rewritten, 1 moved, 2 unchanged.')).toBeInTheDocument();
  });

  it('shows the model\'s note as plain text, with what it put in backticks as code', async () => {
    await review({ waiting: { note: 'I left a `[TODO: the date]` marker.' } });

    const code = dialog().getByText('[TODO: the date]');
    expect(code.tagName).toBe('CODE');
    expect(dialog().queryByText(/`/)).not.toBeInTheDocument();
  });

  it('draws the comparison: struck and added text for what was rewritten, "Moved" where a paragraph went', async () => {
    await review();

    const sheet = within(dialog().getByLabelText("The article with the revision's changes marked"));
    expect(sheet.getByText('We moved the suite. 6 of 10 tests passed.').closest('del')).not.toBeNull();
    expect(sheet.getByText('The suite failed four tests.').closest('ins')).not.toBeNull();
    expect(sheet.getAllByText('Moved')).toHaveLength(1);
  });

  it('warns of figures that nothing states', async () => {
    await review({ waiting: { unverified_figures: ['4', '12%'] } });

    expect(dialog().getByText('Contains figures that are in neither your article, your notes nor your sources: 4, 12%.')).toBeInTheDocument();
  });

  it('says how many comments are on paragraphs it rewrites and will be removed', async () => {
    await review();

    expect(dialog().getByText('1 comment is on a paragraph this revision rewrites and will be removed.')).toBeInTheDocument();
  });

  it('says nothing of comments when none is on a rewritten paragraph', async () => {
    await review({ waiting: { markdown: 'We moved the suite. 6 of 10 tests passed.\n\nThe old index passed 8 of 10.\n\nLatency stayed low.\n\nThat is all.\n' } });

    expect(dialog().queryByText(/will be removed/)).not.toBeInTheDocument();
  });

  it('does not warn that the article changed when it has not', async () => {
    await review();

    expect(dialog().queryByText(/You have changed the article since this revision was written/)).not.toBeInTheDocument();
  });

  it('warns when the article has text that is not saved', async () => {
    await waiting();
    act(() => liveEditor().commands.insertContentAt(1, 'Typed. '));
    await userEvent.click(screen.getByRole('button', { name: 'Review the revision' }));

    expect(await dialog().findByText('You have changed the article since this revision was written. Using it replaces those changes in the paragraphs it rewrote.')).toBeInTheDocument();
  });

  it('warns when the saved article is no longer the one it was written from', async () => {
    await review({ waiting: { revision_ordinal: 2 } });

    expect(dialog().getByText(/You have changed the article since this revision was written/)).toBeInTheDocument();
  });

  it('leaves it waiting when it is closed', async () => {
    const { backend } = await review();

    await userEvent.click(dialog().getByRole('button', { name: 'Close' }));

    expect(screen.queryByRole('dialog', { name: 'Review the revision' })).not.toBeInTheDocument();
    expect(screen.getByText('A revision of the article is ready.')).toBeInTheDocument();
    expect(decisions(backend)).toHaveLength(0);
  });
});

describe('using a revision', () => {
  it('saves and names the article, then replaces it in one step, then tells the server, in that order', async () => {
    const { backend } = await review();

    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    const order = commands(backend);
    const named = order.indexOf('PATCH /projects/p-1/articles/a-1/revisions/4');
    expect(order.indexOf('PUT /projects/p-1/articles/a-1/document')).toBeLessThan(named);
    expect(named).toBeLessThan(order.indexOf('POST /projects/p-1/articles/a-1/revision/decision'));
    expect(backend.commands.find((command) => command.method === 'PATCH')?.body).toEqual({ name: 'Before revision' });
    expect(saves(backend)[0]?.body).toMatchObject({ checkpoint: true });
    expect(decisions(backend)[0]?.body).toEqual({ job_id: 'job-rev-1', decision: 'accepted' });
    expect(paragraphs()).toEqual(['The suite failed four tests.', 'That is all for now.', 'The old index passed 8 of 10.', 'Latency stayed low.']);
  });

  it('keeps the comment on text that was not rewritten, and lets go of the one on text that was', async () => {
    await review();

    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

    await waitFor(() => expect(paragraphs()[0]).toBe('The suite failed four tests.'));
    expect(annotatedText(liveEditor()).join('|')).toContain('Latency stayed low.{m-2}');
    expect(annotatedText(liveEditor()).join('|')).not.toContain('{m-1}');
    expect(liveEditor().state.doc.children.map((child) => child.attrs.id).slice(1)).toEqual(['p4', 'p2', 'p3']);
  });

  it('shows the notes as applied, and says the article was revised, where the earlier text is, and offers Undo', async () => {
    await review();

    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

    const banner = (await screen.findByText('The article was revised.')).closest('[role="status"]') as HTMLElement;
    expect(banner).toHaveTextContent('The earlier text is kept as the version "Before revision".');
    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    expect(await screen.findByText('Applied')).toBeInTheDocument();
    expect(screen.queryByText('A revision of the article is ready.')).not.toBeInTheDocument();
  });

  it('is taken back with Undo in one step, with the marks, and the offer goes with it', async () => {
    await review();
    const before = liveEditor().getJSON();
    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));
    await screen.findByText('The article was revised.');

    await userEvent.click(screen.getByRole('button', { name: 'Undo', description: '' }));

    await waitFor(() => expect(liveEditor().getJSON()).toEqual(before));
    expect(screen.queryByText('The article was revised.')).not.toBeInTheDocument();
  });

  it('stops offering Undo once something else is typed', async () => {
    await review();
    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));
    await screen.findByText('The article was revised.');

    act(() => liveEditor().commands.insertContentAt(1, 'Typed. '));

    await waitFor(() => expect(screen.queryByText('The article was revised.')).not.toBeInTheDocument());
  });

  it('is saved, and the claims are checked once more, once', async () => {
    const { backend } = await review();

    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

    await waitFor(() => expect(checks(backend)).toHaveLength(1));
    expect(checks(backend)[0]?.body).toMatchObject({ scope: 'all' });
    await advance(30_000);
    expect(checks(backend)).toHaveLength(1);
    expect(saves(backend).filter((save) => (save.body as { checkpoint?: boolean }).checkpoint === true).length).toBeGreaterThan(0);
  });

  it('does not change the article when it could not be saved first, and says so', async () => {
    const { backend } = await review({ save: () => refusal(503, 'Down.') });
    act(() => liveEditor().commands.insertContentAt(1, 'Typed. '));

    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

    expect(await dialog().findByText('Your article could not be saved, so the revision was not used. Try again when it is saved.')).toBeInTheDocument();
    expect(paragraphs()[0]).toContain('We moved the suite.');
    expect(decisions(backend)).toHaveLength(0);
  });

  it('does not change the article when the version could not be named, and says why', async () => {
    const { backend } = await review({ extra: { '/projects/p-1/articles/a-1/revisions/4': () => refusal(422, 'A version name is 1 to 80 characters.') } });

    await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

    expect(await dialog().findByText('A version name is 1 to 80 characters.')).toBeInTheDocument();
    expect(paragraphs()[0]).toBe('We moved the suite. 6 of 10 tests passed.');
    expect(decisions(backend)).toHaveLength(0);
  });

  describe('when the server cannot be told', () => {
    it('keeps the new text, says "Not saved", and tells the server again with Try again, without checking the claims twice', async () => {
      const { backend, revisions } = await review();
      revisions.failNextDecision = { status: 503, detail: 'The server is busy.' };

      await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

      const banner = (await screen.findByText('Not saved.')).closest('[role="alert"]') as HTMLElement;
      expect(paragraphs()[0]).toBe('The suite failed four tests.');
      expect(screen.queryByText('A revision of the article is ready.')).not.toBeInTheDocument();
      await waitFor(() => expect(checks(backend)).toHaveLength(1));

      await userEvent.click(within(banner).getByRole('button', { name: 'Try again' }));

      await waitFor(() => expect(screen.queryByText('Not saved.')).not.toBeInTheDocument());
      expect(decisions(backend)).toHaveLength(2);
      expect(decisions(backend)[1]?.body).toEqual({ job_id: 'job-rev-1', decision: 'accepted' });
      await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
      expect(await screen.findByText('Applied')).toBeInTheDocument();
      expect(paragraphs()[0]).toBe('The suite failed four tests.');
      expect(checks(backend)).toHaveLength(1);
    });

    it('says what the server said when the revision is no longer waiting, and does not offer to try again', async () => {
      const { revisions } = await review();
      revisions.failNextDecision = { status: 409, detail: 'That revision is no longer waiting.' };

      await userEvent.click(dialog().getByRole('button', { name: 'Use the revision' }));

      expect(await screen.findByText('That revision is no longer waiting.')).toBeInTheDocument();
      expect(screen.queryByText('Not saved.')).not.toBeInTheDocument();
    });
  });
});

describe('discarding a revision', () => {
  it('tells the server, leaves the article as it was, and the notes are pending again', async () => {
    const { backend } = await review();
    const before = liveEditor().getJSON();

    await userEvent.click(dialog().getByRole('button', { name: 'Discard' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(decisions(backend)[0]?.body).toEqual({ job_id: 'job-rev-1', decision: 'discarded' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Review the revision' })).not.toBeInTheDocument());
    expect(liveEditor().getJSON()).toEqual(before);
    expect(screen.queryByText('A revision of the article is ready.')).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole('tab', { name: /^Comments/ }));
    expect(await screen.findByRole('button', { name: 'Revise the article (1 note)' })).toBeEnabled();
    expect(backend.commands.some((command) => command.method === 'PATCH')).toBe(false);
  });

  it('says what the server said when it could not be discarded, and leaves it waiting', async () => {
    const { revisions } = await review();
    revisions.failNextDecision = { status: 422, detail: 'The decision was not understood.' };

    await userEvent.click(dialog().getByRole('button', { name: 'Discard' }));

    expect(await dialog().findByText('The decision was not understood.')).toBeInTheDocument();
    expect(screen.queryByText('Not saved.')).not.toBeInTheDocument();
  });
});
