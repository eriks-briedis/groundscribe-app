import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { jobPlace } from '@/app/modelCallPlaces';
import { annotatedText, select, stubLayout } from '@/editor/testing';
import { noConnection, refusal, type RecordedRequest } from '@/test/backend';
import { comment, commentList, editProgress, editsDone, editsProposed, lastRun, proposal } from '@/test/comments';
import { commentedArticle, openWithComments } from '@/test/commentsScreen';
import { liveEditor, saves } from '@/test/editorScreen';
import { ARTICLE } from '@/test/projects';
import { stubWindowWidth } from '@/test/windowWidth';
import { REFRESH_DELAY_MS } from '../useRefreshedList';

import { IN_A_TABLE } from './cards';
import { newCommentId } from './commentId';

vi.mock('./commentId');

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
const form = () => within(screen.getByRole('form', { name: 'New comment' }));
const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

async function openComposer(needle = 'old index') {
  act(() => select(liveEditor(), needle));
  // The toolbar's button: beside the selection there is a second one while the article has the focus.
  await userEvent.click(within(screen.getByRole('toolbar', { name: 'Formatting' })).getByRole('button', { name: 'Comment on selection' }));
  return screen.findByRole('textbox', { name: 'New comment on the selection' });
}

describe('the tabs', () => {
  it('count the comments, and the Comments tab says how to add one while there are none', async () => {
    await openWithComments({ article: commentedArticle({}) });

    expect(await screen.findByRole('tab', { name: 'Comments · 0' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Comments · 0' }));
    expect(panel().getByText('Select text in the article and press Comment on selection to say what should change.')).toBeInTheDocument();
  });

  it('count what the server lists', async () => {
    await openWithComments({ list: commentList([comment(), comment({ id: 'm-2', body: 'Cut it.' })]) });

    expect(await screen.findByRole('tab', { name: 'Comments · 2' })).toBeInTheDocument();
  });
});

/** Where a comment is written: in a box at the selection on a wide window, and in the Comments sheet on a narrower one. */
describe.each([
  ['in a box at the selection', 1440],
  ['in the Comments sheet', 1100],
])('writing a comment on the selection, %s', (_place, width) => {
  beforeEach(() => {
    stubWindowWidth(width);
    vi.mocked(newCommentId).mockReturnValue('00000000-0000-4000-8000-000000000001');
  });

  it('opens a text area to write in, with the selected text and a text area to write in', async () => {
    await openWithComments({ article: commentedArticle({}) });

    const field = await openComposer();

    if (width < 1280) expect(screen.getByRole('dialog', { name: 'Comments' })).toBeInTheDocument();
    else expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(form().getByText('old index')).toBeInTheDocument();
    // A sheet takes the focus to its own first control when it opens, as it always has.
    if (width >= 1280) expect(field).toHaveFocus();
    expect(field).toHaveAttribute('placeholder', 'What should change here?');
  });

  it('marks the text and saves the comment with the writer\'s own id when Add comment is pressed', async () => {
    const { backend } = await openWithComments({
      article: commentedArticle({}),
      extra: { '/projects/p-1/articles/a-1/comments/00000000-0000-4000-8000-000000000001': () => new Response(JSON.stringify(comment({ id: '00000000-0000-4000-8000-000000000001' })), { status: 201 }) },
    });
    await userEvent.type(await openComposer(), 'Use the failed example instead.');

    await userEvent.click(form().getByRole('button', { name: 'Add comment' }));

    await waitFor(() => expect(backend.commands.find((command) => command.method === 'PUT' && command.path.includes('/comments/'))).toBeDefined());
    expect(backend.commands.find((command) => command.path.includes('/comments/0000'))?.body).toEqual({
      body: 'Use the failed example instead.',
      quote: 'old index',
      scope: 'selection',
    });
    expect(annotatedText(liveEditor())).toContain('old index{00000000-0000-4000-8000-000000000001}');
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'New comment on the selection' })).not.toBeInTheDocument());
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });

  it('adds the comment with Ctrl and Enter', async () => {
    const { backend } = await openWithComments({
      article: commentedArticle({}),
      extra: { '/projects/p-1/articles/a-1/comments/00000000-0000-4000-8000-000000000001': () => new Response(JSON.stringify(comment()), { status: 201 }) },
    });
    await userEvent.type(await openComposer(), 'Shorter.{Control>}{Enter}{/Control}');

    await waitFor(() => expect(backend.commands.some((command) => command.path.endsWith('0001'))).toBe(true));
  });

  it('does not add an empty comment', async () => {
    await openWithComments({ article: commentedArticle({}) });
    await openComposer();

    expect(form().getByRole('button', { name: 'Add comment' })).toBeDisabled();
  });

  it('takes the mark out again and says why when the comment could not be saved', async () => {
    await openWithComments({
      article: commentedArticle({}),
      extra: { '/projects/p-1/articles/a-1/comments/00000000-0000-4000-8000-000000000001': () => refusal(409, 'An article can hold 200 comments.') },
    });
    await userEvent.type(await openComposer(), 'Shorter.');

    await userEvent.click(form().getByRole('button', { name: 'Add comment' }));

    expect(await form().findByText('An article can hold 200 comments.')).toBeInTheDocument();
    expect(annotatedText(liveEditor()).join('')).not.toContain('{0000');
    expect(screen.getByRole('textbox', { name: 'New comment on the selection' })).toHaveValue('Shorter.');
  });

  it('says so when the selection moved before Add comment was pressed', async () => {
    const { backend } = await openWithComments({ article: commentedArticle({}) });
    await userEvent.type(await openComposer(), 'Shorter.');
    act(() => select(liveEditor(), 'The old'));

    await userEvent.click(form().getByRole('button', { name: 'Add comment' }));

    expect(await form().findByText('The selection changed. Select the text again and press Comment on selection.')).toBeInTheDocument();
    expect(backend.commands.filter((command) => command.method === 'PUT' && command.path.includes('/comments/'))).toHaveLength(0);
  });

  it('is given up with Cancel, and with Escape, and the editor has the focus again', async () => {
    await openWithComments({ article: commentedArticle({}) });
    await openComposer();

    await userEvent.click(form().getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('textbox', { name: 'New comment on the selection' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();

    const field = await openComposer();
    await userEvent.type(field, 'Never mind.{Escape}');
    expect(screen.queryByRole('textbox', { name: 'New comment on the selection' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });
});

describe('the comments listed', () => {
  const two = () =>
    commentList([
      comment({ id: 'm-2', body: 'Cut this in half.', quote: 'The old index passed 8 of 10.', created_at: '2026-03-01T10:00:00Z' }),
      comment({ id: 'm-1', body: 'Lead with what went wrong.', quote: 'We moved the retrieval suite to the new index last week and read it as a decent first result.' }),
    ]);

  it('are in the order of the article, numbered, each with the start of its text and its state', async () => {
    await openWithComments({ article: commentedArticle({ first: true, second: true }), list: two() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 2' }));

    const cards = await panel().findAllByRole('listitem');
    expect(cards).toHaveLength(2);
    expect(cards[0]).toHaveTextContent('1Lead with what went wrong.Pending');
    expect(cards[0]).toHaveTextContent('On: We moved the retrieval suite to the new index…');
    expect(cards[1]).toHaveTextContent('2Cut this in half.Pending');
    expect(cards[1]).toHaveTextContent('On: The old index passed 8 of 10.');
  });

  it('are numbered in the article the same way', async () => {
    await openWithComments({ article: commentedArticle({ first: true, second: true }), list: two() });
    await screen.findByRole('tab', { name: 'Comments · 2' });

    await waitFor(() => expect(within(screen.getByRole('textbox', { name: 'Article' })).getAllByRole('img').map((badge) => badge.textContent)).toEqual(['1', '2']));
  });

  it('scroll to their text and highlight it when the card is pressed, and let go when it is pressed again', async () => {
    await openWithComments({ article: commentedArticle({ first: true }), list: commentList([comment()]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');

    await userEvent.click(await panel().findByRole('button', { name: /Lead with what went wrong/ }));

    expect(scrolled.mock.contexts.some((element) => (element as Element).hasAttribute('data-comment-id'))).toBe(true);
    expect(screen.getByRole('textbox', { name: 'Article' }).querySelector('.comment-mark--selected')).toHaveTextContent('We moved the suite.');

    await userEvent.click(panel().getByRole('button', { name: /Lead with what went wrong/ }));
    expect(screen.getByRole('textbox', { name: 'Article' }).querySelector('.comment-mark--selected')).toBeNull();
  });

  it('open their card when the text is pressed in the article', async () => {
    await openWithComments({ article: commentedArticle({ first: true }), list: commentList([comment()]) });
    await screen.findByRole('tab', { name: 'Comments · 1' });

    await userEvent.click(within(screen.getByRole('textbox', { name: 'Article' })).getByText('We moved the suite.'));

    expect(screen.getByRole('tab', { name: /^Comments/, selected: true })).toBeInTheDocument();
    expect(panel().getByRole('button', { name: /Lead with what went wrong/ })).toHaveAttribute('aria-pressed', 'true');
  });

  it('can be edited, which sends the new words with the old quote', async () => {
    const { backend, server } = await openWithComments({
      list: commentList([comment()]),
      extra: { '/projects/p-1/articles/a-1/comments/m-1': (request: RecordedRequest) => (request.method === 'PUT' ? comment({ body: 'Lead with the failure.' }) : new Response(null, { status: 204 })) },
    });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Edit' }));
    const field = panel().getByRole('textbox', { name: 'Edit comment 1' });
    expect(field).toHaveValue('Lead with what went wrong.');
    await userEvent.clear(field);
    await userEvent.type(field, 'Lead with the failure.');
    server.list.comments[0] = comment({ body: 'Lead with the failure.' });
    await userEvent.click(panel().getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(backend.commands.find((command) => command.method === 'PUT' && command.path.endsWith('/m-1'))?.body).toEqual({
      body: 'Lead with the failure.',
      quote: 'We moved the retrieval suite to the new index.',
      scope: 'selection',
    }));
    expect(await panel().findByText('Lead with the failure.')).toBeInTheDocument();
    expect(panel().queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('can be deleted, which takes the mark out of the article', async () => {
    const { backend, server } = await openWithComments({
      list: commentList([comment()]),
      extra: {
        '/projects/p-1/articles/a-1/comments/m-1': (request: RecordedRequest) => {
          if (request.method === 'DELETE') server.list = commentList();
          return new Response(null, { status: 204 });
        },
      },
    });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Delete' }));

    await waitFor(() => expect(backend.commands.some((command) => command.method === 'DELETE' && command.path.endsWith('/m-1'))).toBe(true));
    await waitFor(() => expect(annotatedText(liveEditor()).join('')).not.toContain('{m-1}'));
    expect(await screen.findByRole('tab', { name: 'Comments · 0' })).toBeInTheDocument();
  });

  it('keep their mark when the server refuses to let them go', async () => {
    await openWithComments({ list: commentList([comment()]), extra: { '/projects/p-1/articles/a-1/comments/m-1': () => refusal(500, 'Broken.') } });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Delete' }));

    expect(await panel().findByRole('alert')).toHaveTextContent('Broken.');
    expect(annotatedText(liveEditor()).join('')).toContain('{m-1}');
  });

  it('show the sentence of an attempt that failed, with Try again', async () => {
    const { backend } = await openWithComments({ list: commentList([comment({ error: 'The model proposed no change. Reword the comment and try again.' })]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    expect(await panel().findByText('The model proposed no change. Reword the comment and try again.')).toBeInTheDocument();
    expect(panel().queryByRole('button', { name: 'Fix this' })).not.toBeInTheDocument();
    await userEvent.click(panel().getByRole('button', { name: 'Try again' }));

    await waitFor(() => expect(backend.commands.find((command) => command.path.endsWith('/comments/fix'))?.body).toEqual({ comment_ids: ['m-1'] }));
  });

  it('say that the text of a comment is in a table, which the model does not change, and offer no fix', async () => {
    await openWithComments({ list: commentList([comment({ error: IN_A_TABLE })]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    expect(await panel().findByText(IN_A_TABLE)).not.toHaveClass('failure');
    expect(panel().getByText('By hand')).toBeInTheDocument();
    expect(panel().queryByRole('button', { name: 'Fix this' })).not.toBeInTheDocument();
    expect(panel().queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
    expect(panel().queryByRole('checkbox')).not.toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Edit' })).toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Delete' })).toBeInTheDocument();
  });

  it('say that the list could not be read, and read it again on request', async () => {
    let failing = true;
    await openWithComments({ extra: { '/projects/p-1/articles/a-1/comments': () => (failing ? refusal(500, 'Broken.') : commentList([comment()])) } });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 0' }));

    expect(await panel().findByText('The comments could not be read.')).toBeInTheDocument();
    failing = false;
    await userEvent.click(panel().getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('tab', { name: 'Comments · 1' })).toBeInTheDocument();
  });

  it('are read again after the article is saved, which settles which comments the server keeps', async () => {
    const { backend } = await openWithComments({ list: commentList([comment()]) });
    await screen.findByRole('tab', { name: 'Comments · 1' });
    const reads = () => backend.requests.filter((request) => request.method === 'GET' && request.path === '/projects/p-1/articles/a-1/comments').length;
    const before = reads();

    act(() => liveEditor().commands.insertContentAt(1, 'x'));
    await advance(2000);
    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    await advance(REFRESH_DELAY_MS);

    expect(reads()).toBeGreaterThan(before);
  });
});

describe('fixing comments', () => {
  const pair = () =>
    commentList([comment(), comment({ id: 'm-2', body: 'Cut this in half.', quote: 'The old index passed 8 of 10.' })]);
  const fixes = (backend: Awaited<ReturnType<typeof openWithComments>>['backend']) => backend.commands.filter((command) => command.method === 'POST' && command.path.endsWith('/comments/fix'));

  it('sends one comment from its card, after the article has been saved', async () => {
    const { backend } = await openWithComments({ article: commentedArticle({ first: true, second: true }), list: pair() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 2' }));
    act(() => liveEditor().commands.insertContentAt(1, 'Typed. '));

    await userEvent.click((await panel().findAllByRole('button', { name: 'Fix this' }))[0] as HTMLElement);

    await waitFor(() => expect(fixes(backend)).toHaveLength(1));
    expect(fixes(backend)[0]?.body).toEqual({ comment_ids: ['m-1'] });
    const order = backend.commands.map((command) => `${command.method} ${command.path}`);
    expect(order.indexOf('PUT /projects/p-1/articles/a-1/document')).toBeLessThan(order.indexOf('POST /projects/p-1/articles/a-1/comments/fix'));
  });

  it('sends the ticked comments with Fix selected, and every pending one with Fix all pending', async () => {
    const { backend } = await openWithComments({ article: commentedArticle({ first: true, second: true }), list: pair() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 2' }));
    expect(await panel().findByRole('button', { name: 'Fix selected (0)' })).toHaveAttribute('aria-disabled', 'true');
    expect(panel().getByRole('button', { name: 'Fix all pending (2)' })).toBeEnabled();

    await userEvent.click(panel().getByRole('checkbox', { name: 'Select comment 2' }));
    await userEvent.click(panel().getByRole('button', { name: 'Fix selected (1)' }));

    await waitFor(() => expect(fixes(backend)).toHaveLength(1));
    expect(fixes(backend)[0]?.body).toEqual({ comment_ids: ['m-2'] });
    expect(panel().getByRole('checkbox', { name: 'Select comment 2' })).not.toBeChecked();
  });

  it('sends null for Fix all pending', async () => {
    const { backend } = await openWithComments({ article: commentedArticle({ first: true, second: true }), list: pair() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 2' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Fix all pending (2)' }));

    await waitFor(() => expect(fixes(backend)[0]?.body).toEqual({ comment_ids: null }));
  });

  it('explains what is sent and that nothing changes until a proposal is accepted', async () => {
    await openWithComments({ list: pair() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 2' }));

    expect(await panel().findByText(/Sends each selection, nearby context, linked source passages and your instruction to your model endpoint\./)).toHaveTextContent(
      'Nothing changes in the article until you accept a proposal.',
    );
  });

  it('shows the progress with a way to stop, disables the buttons that would start another run, and leaves typing alone', async () => {
    const { backend, server, stream } = await openWithComments({ article: commentedArticle({ first: true, second: true }), list: pair() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 2' }));
    await userEvent.click(await panel().findByRole('button', { name: 'Fix all pending (2)' }));

    expect(await panel().findByText('Writing edits…')).toBeInTheDocument();
    act(() => stream.emit(editProgress(1, 3)));
    // The progress is for the eyes: the live region says "Writing edits…" once, not again with every group.
    expect(panel().getByRole('status')).toHaveTextContent('Writing edits…');
    expect(panel().getByRole('status')).not.toHaveTextContent('1 of 3');
    expect(panel().getByText('1 of 3')).toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Fix all pending (2)' })).toHaveAttribute('aria-disabled', 'true');
    expect(panel().getAllByRole('button', { name: 'Fix this' })[0]).toHaveAttribute('aria-disabled', 'true');
    act(() => liveEditor().commands.insertContentAt(1, 'Still typing. '));
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Still typing.');

    await userEvent.click(panel().getByRole('button', { name: 'Stop' }));
    await waitFor(() => expect(backend.commands.some((command) => command.method === 'DELETE' && command.path.endsWith('/comments/fix'))).toBe(true));

    server.list.run.last = lastRun({ status: 'cancelled', proposed: 0 });
    act(() => stream.emit({ event: 'job.status', data: { status: 'cancelled', terminal: true, error_message: null } }));

    await waitFor(() => expect(panel().queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument());
    expect(panel().getByRole('button', { name: 'Fix all pending (2)' })).not.toHaveAttribute('aria-disabled');
    expect(panel().getByText(/^Stopped\./)).toBeInTheDocument();
  });

  it('shows each proposal as it arrives, and says how the run went when it ends', async () => {
    const { server, stream } = await openWithComments({ list: commentList([comment()]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));
    await userEvent.click(await panel().findByRole('button', { name: 'Fix this' }));
    await panel().findByText('Writing edits…');

    server.propose(proposal());
    act(() => stream.emit(editsProposed(['x-1'], ['m-1'])));
    await advance(REFRESH_DELAY_MS);
    expect(await panel().findByText('Proposed')).toBeInTheDocument();

    server.list.run.last = lastRun();
    act(() => stream.emit(editsDone()));
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true, error_message: null } }));

    expect(await panel().findByText('1 edit was proposed.')).toBeInTheDocument();
    expect(panel().queryByText('Writing edits…')).not.toBeInTheDocument();
  });

  it('says how a run that failed ended', async () => {
    const { server, stream } = await openWithComments({ list: commentList([comment()]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));
    await userEvent.click(await panel().findByRole('button', { name: 'Fix this' }));
    await panel().findByText('Writing edits…');
    server.list.run.last = lastRun({ status: 'failed', proposed: 0, failed: 1, error: 'Your model endpoint refused the request.' });

    act(() => stream.emit({ event: 'job.status', data: { status: 'failed', terminal: true, error_message: 'ReadTimeout: https://endpoint.example/v1 timed out' } }));

    expect(await panel().findByText('Your model endpoint refused the request.')).toBeInTheDocument();
    expect(panel().queryByText(/ReadTimeout/)).not.toBeInTheDocument();
    expect(await panel().findByText('1 comment could not be answered. Each card says why.')).toBeInTheDocument();
  });

  it('links to the model calls of the run that ended, and to nothing before one has', async () => {
    const { server, stream } = await openWithComments({ list: commentList([comment()]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));
    expect(panel().queryByRole('link', { name: 'Show model calls' })).not.toBeInTheDocument();
    await userEvent.click(await panel().findByRole('button', { name: 'Fix this' }));
    await panel().findByText('Writing edits…');
    server.list.run.last = lastRun({ job_id: 'job-edit-4' });

    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true, error_message: null } }));

    expect(await panel().findByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-edit-4'));
  });

  it('follows a run that was already going when the page was opened, to its end', async () => {
    const { server, stream } = await openWithComments({ list: commentList([comment()], [], { running_job_id: 'job-edit-9' }) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    expect(await panel().findByText('Writing edits…')).toBeInTheDocument();
    expect(stream.url()).toMatch(/\/jobs\/job-edit-9\/events$/);
    server.list.run.running_job_id = null;
    act(() => stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true, error_message: null } }));

    await waitFor(() => expect(panel().queryByText('Writing edits…')).not.toBeInTheDocument());
  });

  it('says what the server said when edits are being written already, or nothing can be fixed', async () => {
    await openWithComments({
      list: commentList([comment()]),
      fix: () => refusal(409, 'Edits are still being written. Wait for them or stop them.'),
    });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Fix this' }));

    expect(await panel().findByText('Edits are still being written. Wait for them or stop them.')).toBeInTheDocument();
  });

  it('says how long to wait when fixes are coming too fast', async () => {
    await openWithComments({ list: commentList([comment()]), fix: () => refusal(429, 'Too many requests.', { 'Retry-After': '30' }) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Fix this' }));

    expect(await panel().findByText('Try again in 30s')).toBeInTheDocument();
  });

  it('says that a model connection is needed when the server says there is none, and keeps the buttons from starting', async () => {
    await openWithComments({ list: commentList([comment()]), fix: () => noConnection() });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    await userEvent.click(await panel().findByRole('button', { name: 'Fix this' }));

    expect(await panel().findByText(/Fixing needs a model connection\./)).toBeInTheDocument();
    expect(panel().getByRole('link', { name: 'Add one in Settings' })).toHaveAttribute('href', '/settings/model');
    expect(panel().getByRole('button', { name: 'Fix this' })).toBeDisabled();
    expect(panel().getByRole('button', { name: 'Fix all pending (1)' })).toBeDisabled();
  });

  it('knows there is no model connection from the start', async () => {
    await openWithComments({ list: commentList([comment()]), connected: false });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    expect(await panel().findByText(/Fixing needs a model connection\./)).toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Fix this' })).toBeDisabled();
  });

  it('offers no way to fix when nothing is pending', async () => {
    await openWithComments({ list: commentList([comment({ status: 'applied' })]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));

    expect(await panel().findByText('Applied')).toBeInTheDocument();
    expect(panel().queryByRole('button', { name: /^Fix all pending/ })).not.toBeInTheDocument();
  });
});

describe('from the keyboard', () => {
  const open = async () => {
    await openWithComments({ article: commentedArticle({ first: true }), list: commentList([comment({ id: 'm-1', body: 'Say what went wrong.' })]) });
    await screen.findByRole('tab', { name: 'Comments · 1' });
    return screen.getByRole('textbox', { name: 'Article' });
  };

  it('takes the keyboard to the card of the comment that Alt+Enter opens, in the Comments tab', async () => {
    const content = await open();
    act(() => liveEditor().commands.setTextSelection(3));

    fireEvent.keyDown(content, { key: 'Enter', altKey: true });

    expect(await screen.findByRole('tab', { name: /^Comments/, selected: true })).toBeInTheDocument();
    await waitFor(() => expect(panel().getByRole('button', { name: /Say what went wrong\./ })).toHaveFocus());
    expect(panel().getByRole('button', { name: /Say what went wrong\./ })).toHaveAttribute('aria-pressed', 'true');
  });

  it('brings the keyboard back to the comment\'s text in the article with Escape', async () => {
    const content = await open();
    act(() => liveEditor().commands.setTextSelection(3));
    fireEvent.keyDown(content, { key: 'Enter', altKey: true });
    await waitFor(() => expect(panel().getByRole('button', { name: /Say what went wrong\./ })).toHaveFocus());
    act(() => liveEditor().commands.setTextSelection(liveEditor().state.doc.content.size - 1));

    await userEvent.keyboard('{Escape}');

    expect(content).toHaveFocus();
    const { from } = liveEditor().state.selection;
    expect(liveEditor().state.doc.textBetween(from, from + 'We moved the suite.'.length)).toBe('We moved the suite.');
  });

  it('does not take the keyboard to the card when the comment is opened with the pointer', async () => {
    await open();

    await userEvent.click(screen.getByText('We moved the suite.'));

    expect(await panel().findByRole('button', { name: /Say what went wrong\./ })).not.toHaveFocus();
  });

  it('keeps Escape for the composer, which gives up the comment and leaves the keyboard in the article', async () => {
    await openWithComments({ article: commentedArticle({}) });
    await openComposer();

    await userEvent.keyboard('{Escape}');

    expect(screen.queryByRole('textbox', { name: 'New comment on the selection' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });

  it('keeps the focus on the button that started a run of edits, which only says it is unavailable while it runs', async () => {
    await openWithComments({ article: commentedArticle({ first: true }), list: commentList([comment({ id: 'm-1' })]) });
    await userEvent.click(await screen.findByRole('tab', { name: 'Comments · 1' }));
    const fix = panel().getByRole('button', { name: 'Fix this' });
    fix.focus();

    await userEvent.keyboard('{Enter}');

    await waitFor(() => expect(fix).toHaveAttribute('aria-disabled', 'true'));
    expect(fix).toHaveFocus();
  });
});
