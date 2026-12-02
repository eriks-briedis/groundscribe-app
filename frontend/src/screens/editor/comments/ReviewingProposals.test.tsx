import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { CommentList, EditProposalOut } from '@/api/comments';
import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { annotatedText, comment as commentMark, doc, paragraph, select, stubLayout, text } from '@/editor/testing';
import type { DocumentJSON } from '@/editor';
import { refusal, type RecordedRequest } from '@/test/backend';
import { blocksTarget, comment, commentList, lastRun, proposal, rangeTarget } from '@/test/comments';
import { openWithComments, type CommentsScreen } from '@/test/commentsScreen';
import { OPENED, liveEditor, saves, status } from '@/test/editorScreen';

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

const panel = () => within(screen.getByRole('region', { name: 'Comments' }));
const article = () => screen.getByRole('textbox', { name: 'Article' });
/** The first paragraph's text, without the badges and buttons drawn around it. */
const firstParagraph = () => liveEditor().state.doc.firstChild?.textContent;
const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

const NEW_TEXT = 'The new index failed four tests.';

const opened = (document: DocumentJSON): OpenedDocument => ({ ...OPENED, document: document as unknown as StoredDocument });

/** "We moved the suite." (comment 1) and "6 of 10 tests passed" (comment 2) in one paragraph, then a second paragraph. */
const TWO_IN_ONE_BLOCK = opened(
  doc(
    paragraph(
      'intro',
      text('We moved the suite.', commentMark('m-1')),
      text(' '),
      text('6 of 10 tests passed', commentMark('m-3')),
      text('. A decent first result.'),
    ),
    paragraph('next', text('The old index passed 8 of 10.')),
  ),
);

const M1 = () => comment({ status: 'proposed' });
const M3 = () => comment({ id: 'm-3', body: 'Say it in words.', quote: '6 of 10 tests passed', status: 'proposed' });
const X1 = (overrides: Partial<EditProposalOut> = {}) => proposal({ replacement: NEW_TEXT, ...overrides });
const X3 = (overrides: Partial<EditProposalOut> = {}) =>
  proposal({
    id: 'x-3',
    comment_ids: ['m-3'],
    target: rangeTarget({ start: 20, end: 40, quote: '6 of 10 tests passed' }),
    original: '6 of 10 tests passed',
    replacement: 'Six of ten tests passed',
    ...overrides,
  });

async function reviewing(list: CommentList, setup: Parameters<typeof openWithComments>[0] = {}): Promise<CommentsScreen> {
  const screenState = await openWithComments({ article: TWO_IN_ONE_BLOCK, list, ...setup });
  await userEvent.click(await screen.findByRole('tab', { name: /^Comments · / }));
  await panel().findAllByRole('listitem');
  return screenState;
}

const decisions = (backend: CommentsScreen['backend']) =>
  backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/proposals/decisions').map((command) => (command.body as { decisions: unknown[] }).decisions);
const fixes = (backend: CommentsScreen['backend']) => backend.commands.filter((command) => command.method === 'POST' && command.path.endsWith('/comments/fix'));
const card = (number: number) => panel().getAllByRole('listitem')[number - 1] as HTMLElement;

describe('an edit that was proposed', () => {
  it('is drawn in the article, struck through and followed by the new text, while the article itself is not changed', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    const removed = article().querySelector('.proposal-removed');
    expect(removed).toHaveTextContent('We moved the suite.');
    expect(article().querySelector('ins.proposal__added')).toHaveTextContent(NEW_TEXT);
    expect(annotatedText(liveEditor()).join('')).toContain('We moved the suite.{m-1}');
    expect(saves(backend)).toHaveLength(0);
  });

  it('is on its card with "Proposed", the model\'s note, and Accept, Reject and Retry', async () => {
    await reviewing(commentList([M1()], [X1({ note: 'Rewrites the opening. The count keeps its link.' })]));

    expect(card(1)).toHaveTextContent('Proposed');
    expect(within(card(1)).getByText('Rewrites the opening. The count keeps its link.')).toBeInTheDocument();
    for (const name of ['Accept', 'Reject', 'Retry']) expect(within(card(1)).getByRole('button', { name })).toBeInTheDocument();
  });

  it('warns about figures that are in neither the sources nor the original text', async () => {
    await reviewing(commentList([M1()], [X1({ unverified_figures: ['42%', '9 of 10'] })]));

    expect(within(card(1)).getByText('Contains figures that are not in your sources or the original text: 42%, 9 of 10.')).toBeInTheDocument();
  });

  it('adds nothing to the card when every figure was found', async () => {
    await reviewing(commentList([M1()], [X1()]));

    expect(within(card(1)).queryByText(/Contains figures/)).not.toBeInTheDocument();
  });

  it('is counted in the header, in the singular and the plural', async () => {
    await reviewing(commentList([M1(), M3()], [X1(), X3()]));
    expect(status()).toHaveTextContent('Saved, revision 3 · 2 proposals not yet applied');

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Reject' }));

    await waitFor(() => expect(status()).toHaveTextContent('Saved, revision 3 · 1 proposal not yet applied'));
  });

  it('is introduced by where it comes from, and that the article is not changed by it', async () => {
    await reviewing(commentList([M1(), M3()], [X1(), X3({ revision_ordinal: 2 })]));
    expect(panel().getByText('2 edits were written against earlier revisions. Nothing is in the article until you accept it.')).toBeInTheDocument();
  });

  it('names the revision when all of them were written against the same one', async () => {
    await reviewing(commentList([M1()], [X1({ revision_ordinal: 16 })]));

    expect(panel().getByText('One edit was written against revision 16. Nothing is in the article until you accept it.')).toBeInTheDocument();
  });

  it('is told once for a comment that two of them share', async () => {
    const group = X1({ comment_ids: ['m-1', 'm-3'], target: rangeTarget({ start: 0, end: 40, quote: 'We moved the suite. 6 of 10 tests passed' }) });
    await reviewing(commentList([M1(), M3()], [group]));

    expect(within(card(1)).getByText('One edit answers comments 1 and 2 together.')).toBeInTheDocument();
    expect(within(card(2)).getByText('One edit answers comments 1 and 2 together.')).toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Accept all (1)' })).toBeInTheDocument();
  });
});

describe('accepting an edit', () => {
  it('puts it in the article, keeps the comment on the new text, and tells the server it was accepted', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(annotatedText(liveEditor())[0]).toBe(`${NEW_TEXT}{m-1}`));
    expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'accepted' }]]);
    expect(article().querySelector('.proposal')).toBeNull();
    expect(await panel().findByText('Applied')).toBeInTheDocument();
    expect(status()).not.toHaveTextContent('not yet applied');
  });

  it('is saved as a version of its own, and the claims are checked once more', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(saves(backend).some((save) => (save.body as { checkpoint?: boolean }).checkpoint === true)).toBe(true));
    await waitFor(() => expect(backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/claims/check')).toHaveLength(1));
    expect(backend.commands.find((command) => command.path === '/projects/p-1/articles/a-1/claims/check')?.body).toMatchObject({ scope: 'all' });
  });

  it('can be done with the button in the article as well', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    await userEvent.click(within(article()).getByRole('button', { name: 'Accept edit 1' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(annotatedText(liveEditor())[0]).toBe(`${NEW_TEXT}{m-1}`);
  });

  it('is one step in the editor\'s own history', async () => {
    await reviewing(commentList([M1()], [X1()]));
    const before = JSON.stringify(liveEditor().getJSON());

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(annotatedText(liveEditor())[0]).toBe(`${NEW_TEXT}{m-1}`));
    act(() => void liveEditor().commands.undo());

    expect(JSON.stringify(liveEditor().getJSON())).toBe(before);
  });

  describe('when the server could not be told', () => {
    /** A decisions route that answers 409 until `mend` is called, after which the fake server takes the decisions. */
    function failing() {
      const state: { server: CommentsScreen['server'] | null; gate: Promise<void> } = { server: null, gate: Promise.resolve() };
      let failing = true;
      let release = () => undefined as void;
      state.gate = new Promise<void>((resolve) => {
        release = resolve;
      });
      const route = async (request: RecordedRequest) => {
        await state.gate;
        if (failing) return refusal(409, 'That edit was already decided.');
        return state.server?.decide((request.body as { decisions: { proposal_id: string; decision: string }[] }).decisions);
      };
      return { state, route, release, mend: () => void (failing = false) };
    }

    it('keeps the edit in the article and the text typed meanwhile, and says on the card that it is not saved', async () => {
      const held = failing();
      const screenState = await reviewing(commentList([M1()], [X1()]), { extra: { '/projects/p-1/articles/a-1/proposals/decisions': held.route } });
      held.state.server = screenState.server;

      await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
      act(() => void liveEditor().view.dispatch(liveEditor().state.tr.insertText('Typed. ', 1)));
      held.release();

      await waitFor(() => expect(card(1)).toHaveTextContent('Not saved'));
      expect(firstParagraph()).toBe(`Typed. ${NEW_TEXT} 6 of 10 tests passed. A decent first result.`);
      expect(card(1)).toHaveTextContent('That edit was already decided.');
      expect(within(card(1)).queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
      expect(article().querySelector('.proposal')).toBeNull();
    });

    it('sends the decision again with Try again, and then the card is the one of an applied edit', async () => {
      const held = failing();
      const { server, backend } = await reviewing(commentList([M1()], [X1()]), { extra: { '/projects/p-1/articles/a-1/proposals/decisions': held.route } });
      held.state.server = server;
      held.release();
      await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
      await waitFor(() => expect(card(1)).toHaveTextContent('Not saved'));

      held.mend();
      await userEvent.click(within(card(1)).getByRole('button', { name: 'Try again' }));

      await waitFor(() => expect(card(1)).toHaveTextContent('Applied'));
      expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'accepted' }], [{ proposal_id: 'x-1', decision: 'accepted' }]]);
      expect(firstParagraph()).toBe(`${NEW_TEXT} 6 of 10 tests passed. A decent first result.`);
    });

    it('does not take back an edit that was taken back by hand when the server could not be told', async () => {
      const held = failing();
      held.release();
      const merged = opened(doc(paragraph('intro', text(NEW_TEXT, commentMark('m-1'))), paragraph('next', text('The old index passed 8 of 10.'))));
      await reviewing(commentList([comment({ status: 'applied' })], [X1({ status: 'accepted', original: 'We moved the suite.' })], { last: lastRun() }), {
        article: merged,
        extra: { '/projects/p-1/articles/a-1/proposals/decisions': held.route },
      });

      await userEvent.click(within(card(1)).getByRole('button', { name: 'Undo' }));

      await waitFor(() => expect(card(1)).toHaveTextContent('Not saved'));
      expect(firstParagraph()).toBe('We moved the suite.');
    });
  });

  it('skips the claims check where there is no model connection', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]), { connected: false });

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    await advance(500);
    expect(backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/claims/check')).toHaveLength(0);
  });
});

describe('the claims check after accepting', () => {
  const checks = (backend: CommentsScreen['backend']) => backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/claims/check');
  const finishCheck = (stream: CommentsScreen['stream']) =>
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true, error_message: null } }));

  it('is made once, when the last edit has been decided, and not after each one', async () => {
    const { backend } = await reviewing(commentList([M1(), M3()], [X1(), X3()]));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    await advance(1000);
    expect(checks(backend)).toHaveLength(0);

    await userEvent.click(within(card(2)).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(checks(backend)).toHaveLength(1));
    expect(checks(backend)[0]?.body).toEqual({ scope: 'all', claim_ids: null });
  });

  it('is made 20 seconds after the last accepted edit when others are still waiting', async () => {
    const { backend } = await reviewing(commentList([M1(), M3()], [X1(), X3()]));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    await advance(19_000);
    expect(checks(backend)).toHaveLength(0);
    await advance(1_500);

    await waitFor(() => expect(checks(backend)).toHaveLength(1));
  });

  it('is not lost when another is running: an edit accepted meanwhile is looked at when that one has ended', async () => {
    const { backend, stream } = await reviewing(commentList([M1(), M3()], [X1(), X3()]));
    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
    await userEvent.click(within(card(2)).getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(checks(backend)).toHaveLength(1));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(decisions(backend)).toHaveLength(3));
    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(decisions(backend)).toHaveLength(4));
    await advance(500);
    expect(checks(backend)).toHaveLength(1);

    finishCheck(stream);

    await waitFor(() => expect(checks(backend)).toHaveLength(2));
  });
});

describe('rejecting and trying again', () => {
  it('leaves the article as it was and takes the edit away', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Reject' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'rejected' }]]));
    expect(article().querySelector('.proposal')).toBeNull();
    expect(article()).toHaveTextContent('We moved the suite.');
    expect(await within(card(1)).findByRole('button', { name: 'Fix this' })).toBeInTheDocument();
  });

  it('can be done with the button in the article', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    await userEvent.click(within(article()).getByRole('button', { name: 'Reject edit 1' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'rejected' }]]));
  });

  it('rejects the edit and asks for another with Retry', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Retry' }));

    await waitFor(() => expect(fixes(backend)).toHaveLength(1));
    expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'rejected' }]]);
    expect(fixes(backend)[0]?.body).toEqual({ comment_ids: ['m-1'] });
  });

  it('does not ask for another when the edit could not be rejected', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]), { extra: { '/projects/p-1/articles/a-1/proposals/decisions': () => refusal(409, 'Not now.') } });

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Retry' }));

    expect(await panel().findByRole('alert')).toHaveTextContent('Not now.');
    expect(fixes(backend)).toHaveLength(0);
  });
});

describe('all of them at once', () => {
  it('Accept all places each edit from the end of the article towards its start, so earlier places stay right', async () => {
    const { backend } = await reviewing(commentList([M1(), M3()], [X1(), X3()]));

    await userEvent.click(panel().getByRole('button', { name: 'Accept all (2)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(decisions(backend)[0]).toEqual([
      { proposal_id: 'x-3', decision: 'accepted' },
      { proposal_id: 'x-1', decision: 'accepted' },
    ]);
    expect(annotatedText(liveEditor())[0]).toBe(`${NEW_TEXT}{m-1}`);
    expect(firstParagraph()).toBe(`${NEW_TEXT} Six of ten tests passed. A decent first result.`);
    await waitFor(() => expect(backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/claims/check')).toHaveLength(1));
  });

  it('Reject all leaves the article as it was', async () => {
    const { backend } = await reviewing(commentList([M1(), M3()], [X1(), X3()]));

    await userEvent.click(panel().getByRole('button', { name: 'Reject all' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(decisions(backend)[0]).toEqual([
      { proposal_id: 'x-1', decision: 'rejected' },
      { proposal_id: 'x-3', decision: 'rejected' },
    ]);
    expect(firstParagraph()).toBe('We moved the suite. 6 of 10 tests passed. A decent first result.');
  });

  it('explains what accepting does', async () => {
    await reviewing(commentList([M1()], [X1()]));

    expect(panel().getByText(/Accepting saves a new version\. You can undo a single change or the whole batch\./)).toBeInTheDocument();
  });
});

describe('an edit whose text has changed', () => {
  const UNPLACED = 'The text here has changed, so this edit cannot be placed as it is.';

  it('is not drawn, and its card says so, without the server being told', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));

    act(() => liveEditor().commands.insertContentAt(8, 'quickly '));

    expect(await panel().findByText(UNPLACED)).toBeInTheDocument();
    expect(article().querySelector('.proposal')).toBeNull();
    expect(within(card(1)).getByRole('button', { name: 'Fix again on the current text' })).toBeInTheDocument();
    expect(within(card(1)).getByRole('button', { name: 'Dismiss' })).toBeInTheDocument();
    await advance(500);
    expect(decisions(backend)).toEqual([]);
    expect(annotatedText(liveEditor()).join('')).not.toContain(NEW_TEXT);
  });

  it('is offered again, as if nothing had happened, when the keystroke that moved it is undone', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));
    act(() => liveEditor().commands.insertContentAt(8, 'quickly '));
    expect(await panel().findByText(UNPLACED)).toBeInTheDocument();

    act(() => void liveEditor().commands.undo());

    await waitFor(() => expect(panel().queryByText(UNPLACED)).not.toBeInTheDocument());
    expect(card(1)).toHaveTextContent('Proposed');
    expect(article().querySelector('.proposal-removed')).toHaveTextContent('We moved the suite.');
    expect(decisions(backend)).toEqual([]);
  });

  it('is on its card as one that cannot be placed when the page is opened over text that already differs', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1({ target: rangeTarget({ quote: 'We moved the old suite.' }) })]));

    expect(await panel().findByText(UNPLACED)).toBeInTheDocument();
    await advance(500);
    expect(decisions(backend)).toEqual([]);
  });

  it('is reported to the server as stale when the writer tries to accept it', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));
    act(() => liveEditor().commands.insertContentAt(8, 'quickly '));
    await panel().findByText(UNPLACED);

    await userEvent.click(panel().getByRole('button', { name: 'Accept all (1)' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'stale' }]]));
    expect(await panel().findByText('The text changed while this edit was being written, so it was not placed in the article.')).toBeInTheDocument();
    expect(annotatedText(liveEditor()).join('')).not.toContain(NEW_TEXT);
  });

  it('can be fixed again on the current text, which sets the old one aside first', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));
    act(() => liveEditor().commands.insertContentAt(8, 'quickly '));
    await userEvent.click(await within(card(1)).findByRole('button', { name: 'Fix again on the current text' }));

    await waitFor(() => expect(fixes(backend)).toHaveLength(1));
    expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'rejected' }]]);
    expect(fixes(backend)[0]?.body).toEqual({ comment_ids: ['m-1'] });
  });

  it('can be dismissed', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1()]));
    act(() => liveEditor().commands.insertContentAt(8, 'quickly '));

    await userEvent.click(await within(card(1)).findByRole('button', { name: 'Dismiss' }));

    await waitFor(() => expect(decisions(backend).at(-1)).toEqual([{ proposal_id: 'x-1', decision: 'rejected' }]));
    expect(fixes(backend)).toHaveLength(0);
  });

  it('is not reported as one that cannot be placed while it is being put in the article, whose text it has just replaced', async () => {
    const { backend } = await reviewing(commentList([M1(), M3()], [X1(), X3()]));

    await userEvent.click(panel().getByRole('button', { name: 'Accept all (2)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    await advance(500);
    expect(decisions(backend)).toHaveLength(1);
  });

  it('is found at the mark of its comment when text before it was deleted, although its offsets no longer fit', async () => {
    const { backend } = await reviewing(commentList([M3()], [X3()]));
    act(() => void liveEditor().view.dispatch(liveEditor().state.tr.delete(1, 4)));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-3', decision: 'accepted' }]]));
    expect(annotatedText(liveEditor()).join('')).toContain('Six of ten tests passed{m-3}');
  });
});

describe('an edit that is in the article', () => {
  const APPLIED = () => TWO_IN_ONE_BLOCK_AFTER;
  const TWO_IN_ONE_BLOCK_AFTER = opened(
    doc(
      paragraph('intro', text(NEW_TEXT, commentMark('m-1')), text(' 6 of 10 tests passed. A decent first result.')),
      paragraph('next', text('The old index passed 8 of 10.')),
    ),
  );
  const applied = () => commentList([comment({ status: 'applied' })], [X1({ status: 'accepted' })], { last: lastRun() });

  it('is "Applied", and Undo puts the old text back and sets the edit going back to waiting', async () => {
    const { backend } = await reviewing(applied(), { article: APPLIED() });
    expect(card(1)).toHaveTextContent('Applied');

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Undo' }));

    await waitFor(() => expect(annotatedText(liveEditor())[0]).toBe('We moved the suite.{m-1}'));
    expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'undone' }]]);
    expect(await within(card(1)).findByRole('button', { name: 'Accept' })).toBeInTheDocument();
    expect(article().querySelector('.proposal-removed')).toHaveTextContent('We moved the suite.');
  });

  it('is not offered Undo when its mark is gone from the article', async () => {
    await reviewing(applied(), { article: opened(doc(paragraph('intro', text(`${NEW_TEXT} 6 of 10 tests passed.`)))) });

    expect(within(card(1)).queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument();
    expect(within(card(1)).getByRole('button', { name: 'Done' })).toBeInTheDocument();
  });

  it('is not taken back over text the writer has changed since', async () => {
    const { backend } = await reviewing(applied(), { article: APPLIED() });
    act(() => liveEditor().commands.insertContentAt(8, 'quickly '));

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Undo' }));

    expect(await panel().findByRole('alert')).toHaveTextContent('The text changed since the edit was placed, so it cannot be taken back here.');
    expect(decisions(backend)).toHaveLength(0);
    expect(article()).toHaveTextContent('quickly');
  });

  it('is taken back as a whole batch with Undo all, which sends one decision for all of them', async () => {
    const afterBoth = opened(
      doc(
        paragraph('intro', text(NEW_TEXT, commentMark('m-1')), text(' '), text('Six of ten tests passed', commentMark('m-3')), text('. A decent first result.')),
        paragraph('next', text('The old index passed 8 of 10.')),
      ),
    );
    const { backend } = await reviewing(
      commentList(
        [comment({ status: 'applied' }), { ...M3(), status: 'applied' }],
        [X1({ status: 'accepted' }), X3({ status: 'accepted' })],
        { last: lastRun({ proposed: 2 }) },
      ),
      { article: afterBoth },
    );

    await userEvent.click(panel().getByRole('button', { name: 'Undo all (2)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(decisions(backend)[0]).toHaveLength(2);
    expect(firstParagraph()).toBe('We moved the suite. 6 of 10 tests passed. A decent first result.');
  });

  it('does not belong to the batch when it came from an earlier run', async () => {
    await reviewing(
      commentList([comment({ status: 'applied' })], [X1({ status: 'accepted', job_id: 'job-edit-0' })], { last: lastRun({ job_id: 'job-edit-1' }) }),
      { article: APPLIED() },
    );

    expect(panel().queryByRole('button', { name: /^Undo all/ })).not.toBeInTheDocument();
  });

  it('is finished with Done, which deletes the comment and takes its mark out', async () => {
    const { backend, server } = await reviewing(applied(), {
      article: APPLIED(),
      extra: {
        '/projects/p-1/articles/a-1/comments/m-1': (request: RecordedRequest) => {
          if (request.method === 'DELETE') server.list = commentList();
          return new Response(null, { status: 204 });
        },
      },
    });

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Done' }));

    await waitFor(() => expect(backend.commands.some((command) => command.method === 'DELETE' && command.path.endsWith('/m-1'))).toBe(true));
    await waitFor(() => expect(annotatedText(liveEditor()).join('')).not.toContain('{m-1}'));
    expect(article()).toHaveTextContent(NEW_TEXT);
  });
});

describe('an edit of whole blocks', () => {
  const MERGE = opened(
    doc(
      paragraph('a', text('First, we moved the suite.', commentMark('m-1')), text(' Then we moved on.', commentMark('m-1'))),
      paragraph('b', text('The old index passed 8 of 10.', commentMark('m-1'))),
      paragraph('c', text('Nothing else.')),
    ),
  );
  const blocks = (overrides: Partial<EditProposalOut> = {}) =>
    proposal({
      target: blocksTarget({ quote: 'First, we moved the suite. Then we moved on.\n\nThe old index passed 8 of 10.' }),
      original: 'First, we moved the suite. Then we moved on.\n\nThe old index passed 8 of 10.',
      replacement: 'One merged paragraph.',
      ...overrides,
    });

  it('is drawn after the last block, and accepted as one edit that keeps the comment', async () => {
    const { backend } = await reviewing(commentList([M1()], [blocks()]), { article: MERGE });
    expect(article().querySelectorAll('.proposal-removed--block')).toHaveLength(2);
    expect(article().querySelector('.proposal--blocks')).toHaveTextContent('One merged paragraph.');

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-1', decision: 'accepted' }]]));
    expect(annotatedText(liveEditor())).toEqual(['One merged paragraph.{m-1}', 'Nothing else.']);
  });

  it('is taken back to the blocks it replaced, with the ids they had, so it is on offer again', async () => {
    const merged = opened(doc(paragraph('z', text('One merged paragraph.', commentMark('m-1'))), paragraph('c', text('Nothing else.'))));
    await reviewing(commentList([comment({ status: 'applied' })], [blocks({ status: 'accepted' })], { last: lastRun() }), { article: merged });

    await userEvent.click(within(card(1)).getByRole('button', { name: 'Undo' }));

    await waitFor(() => expect(article().querySelectorAll('p[data-block-id="a"], p[data-block-id="b"]')).toHaveLength(2));
    expect(await within(card(1)).findByRole('button', { name: 'Accept' })).toBeInTheDocument();
    expect(article().querySelectorAll('.proposal-removed--block')).toHaveLength(2);
  });
});

describe('what the model suggested outside the selections', () => {
  const OUTSIDE = (overrides: Partial<EditProposalOut> = {}) =>
    proposal({
      id: 'x-9',
      in_scope: false,
      target: rangeTarget({ block_id: 'next', start: 0, end: 29, quote: 'The old index passed 8 of 10.' }),
      original: 'The old index passed 8 of 10.',
      replacement: 'The old index passed 8.',
      note: 'After change 1, this repeats the failure list.',
      ...overrides,
    });

  it('is in a section of its own with the reason, and is not drawn until it is asked for', async () => {
    await reviewing(commentList([M1()], [X1(), OUTSIDE()]));

    const section = within(panel().getByRole('region', { name: 'Outside your selections · 1' }));
    expect(section.getByText('After change 1, this repeats the failure list.')).toBeInTheDocument();
    expect(section.getByText('On: The old index passed 8 of 10.')).toBeInTheDocument();
    expect(article().querySelector('[data-proposal-id="x-9"]')).toBeNull();
  });

  it('is drawn like the others, and scrolled to, with Show suggestion', async () => {
    await reviewing(commentList([M1()], [X1(), OUTSIDE()]));
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');

    await userEvent.click(panel().getByRole('button', { name: 'Show suggestion' }));

    await waitFor(() => expect(article().querySelector('[data-proposal-id="x-9"].proposal')).not.toBeNull());
    expect(article().querySelector('.proposal__tag')).toHaveTextContent('Suggestion');
    expect(scrolled.mock.contexts.some((element) => (element as Element).getAttribute('data-proposal-id') === 'x-9')).toBe(true);
  });

  it('is never part of Accept all', async () => {
    const { backend } = await reviewing(commentList([M1()], [X1(), OUTSIDE()]));
    expect(panel().getByRole('button', { name: 'Accept all (1)' })).toBeInTheDocument();

    await userEvent.click(panel().getByRole('button', { name: 'Accept all (1)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(decisions(backend)[0]).toEqual([{ proposal_id: 'x-1', decision: 'accepted' }]);
    expect(article()).toHaveTextContent('The old index passed 8 of 10.');
  });

  it('is applied when it is accepted, leaving the comments as they were', async () => {
    const { backend } = await reviewing(commentList([M1()], [OUTSIDE()]));

    await userEvent.click(within(panel().getByRole('region', { name: 'Outside your selections · 1' })).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-9', decision: 'accepted' }]]));
    expect(annotatedText(liveEditor()).at(-1)).toBe('The old index passed 8.');
    expect(annotatedText(liveEditor()).join('')).not.toContain('8.{m-1}');
  });

  it('is turned down with Ignore', async () => {
    const { backend } = await reviewing(commentList([M1()], [OUTSIDE()]));

    await userEvent.click(panel().getByRole('button', { name: 'Ignore' }));

    await waitFor(() => expect(decisions(backend)).toEqual([[{ proposal_id: 'x-9', decision: 'rejected' }]]));
    expect(panel().queryByRole('region', { name: /Outside your selections/ })).not.toBeInTheDocument();
  });
});

describe('where the window is narrow', () => {
  it('opens the comments in a dialog from the header, and when text is commented on', async () => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined })));
    await openWithComments({ list: commentList([M1()], [X1()]) });

    expect(screen.queryByRole('tab', { name: /^Comments/ })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Comments · 1' }));

    const dialog = await screen.findByRole('dialog', { name: 'Comments' });
    expect(within(dialog).getByRole('button', { name: 'Accept all (1)' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    act(() => select(liveEditor(), 'old index'));
    await userEvent.click(screen.getByRole('button', { name: 'Comment on selection' }));
    expect(await within(await screen.findByRole('dialog', { name: 'Comments' })).findByRole('textbox', { name: 'New comment on the selection' })).toBeInTheDocument();
  });
});
