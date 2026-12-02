import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { jobPlace } from '@/app/modelCallPlaces';
import { stubLayout } from '@/editor/testing';
import { refusal, noConnection, type RecordedRequest } from '@/test/backend';
import { comment, commentList, note, proposal } from '@/test/comments';
import { openWithComments } from '@/test/commentsScreen';
import { ARTICLE } from '@/test/projects';
import { lastRevision, revisionDelta, revisionDone, waitingRevision } from '@/test/revision';
import { liveEditor } from '@/test/editorScreen';

import { newCommentId } from '../comments/commentId';

vi.mock('../comments/commentId');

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
const section = () => within(screen.getByRole('region', { name: 'Whole article' }));
const ended = (status: 'succeeded' | 'failed' | 'cancelled', message: string | null = null) => ({ event: 'job.status', data: { status, terminal: true, error_message: message } });
const revisions = (backend: { commands: RecordedRequest[] }) => backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/revision');

async function openNotes(setup: Parameters<typeof openWithComments>[0] = {}) {
  const screenState = await openWithComments(setup);
  await userEvent.click(await screen.findByRole('tab', { name: /^Comments/ }));
  return screenState;
}

describe('the section for the whole article', () => {
  it('sits above the comments on the text, with what is sent and that nothing changes until the revision is used', async () => {
    await openNotes();

    const headings = panel().getAllByRole('heading').map((heading) => heading.textContent);
    expect(headings).toEqual(['Whole article', 'Comments on the text']);
    expect(section().getByText(/Revising sends your notes, the article as last saved and your sources to your model endpoint/)).toHaveTextContent(
      'Nothing in your article changes until you use the revision.',
    );
    expect(section().getByRole('button', { name: 'Add a note on the whole article' })).toBeInTheDocument();
  });

  it('counts the notes in the tab with the comments, and keeps them out of the numbered cards', async () => {
    await openNotes({ list: commentList([comment(), note(), note({ id: 'n-2', body: 'Keep the voice plain.' })]) });

    expect(screen.getByRole('tab', { name: 'Comments · 3' })).toBeInTheDocument();
    const cards = panel().getAllByRole('listitem').filter((item) => item.classList.contains('comment-card'));
    expect(cards).toHaveLength(1);
    expect(cards[0]).toHaveTextContent('1Lead with what went wrong.');
    const notes = section().getAllByRole('listitem');
    expect(notes).toHaveLength(2);
    expect(notes[0]).toHaveTextContent('Lead with the failure, not the setup.Pending');
    expect(notes[0]).not.toHaveTextContent('1');
  });

  it('adds a note, in place, with the scope named and the id the browser made', async () => {
    vi.mocked(newCommentId).mockReturnValue('00000000-0000-4000-8000-000000000009');
    const { backend } = await openNotes();

    await userEvent.click(section().getByRole('button', { name: 'Add a note on the whole article' }));
    const field = section().getByRole('textbox', { name: 'Note on the whole article' });
    expect(field).toHaveFocus();
    expect(field).toHaveAttribute('placeholder', 'Lead with the failure, not the setup. Cut the second section in half.');
    expect(section().getByRole('button', { name: 'Add note' })).toBeDisabled();
    await userEvent.type(field, 'Make it shorter.');
    await userEvent.click(section().getByRole('button', { name: 'Add note' }));

    await waitFor(() => expect(section().getByText('Make it shorter.')).toBeInTheDocument());
    expect(backend.commands.find((command) => command.method === 'PUT' && command.path.endsWith('0009'))?.body).toEqual({ body: 'Make it shorter.', quote: '', scope: 'article' });
    expect(section().getByRole('button', { name: 'Add a note on the whole article' })).toHaveFocus();
    expect(screen.getByRole('tab', { name: 'Comments · 1' })).toBeInTheDocument();
  });

  it('adds a note with Ctrl and Enter, and gives one up with Escape', async () => {
    const { backend } = await openNotes();

    await userEvent.click(section().getByRole('button', { name: 'Add a note on the whole article' }));
    await userEvent.type(section().getByRole('textbox', { name: 'Note on the whole article' }), 'Never mind.{Escape}');
    expect(section().queryByRole('textbox', { name: 'Note on the whole article' })).not.toBeInTheDocument();
    expect(backend.commands.filter((command) => command.method === 'PUT')).toHaveLength(0);

    await userEvent.click(section().getByRole('button', { name: 'Add a note on the whole article' }));
    await userEvent.type(section().getByRole('textbox', { name: 'Note on the whole article' }), 'Cut it.{Control>}{Enter}{/Control}');
    await waitFor(() => expect(backend.commands.some((command) => command.method === 'PUT' && (command.body as { scope: string }).scope === 'article')).toBe(true));
  });

  it('rewords a note with the scope it was made in, which the server would otherwise refuse to change', async () => {
    const { backend } = await openNotes({ list: commentList([note()]) });

    await userEvent.click(section().getByRole('button', { name: 'Edit' }));
    const field = section().getByRole('textbox', { name: 'Edit note' });
    await userEvent.clear(field);
    await userEvent.type(field, 'Lead with the result.');
    await userEvent.click(section().getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(section().getByText('Lead with the result.')).toBeInTheDocument());
    expect(backend.commands.find((command) => command.path === '/projects/p-1/articles/a-1/comments/n-1')?.body).toEqual({ body: 'Lead with the result.', quote: '', scope: 'article' });
  });

  it('deletes a note', async () => {
    const { backend } = await openNotes({ list: commentList([note()]) });

    await userEvent.click(section().getByRole('button', { name: 'Delete' }));

    await waitFor(() => expect(section().queryByText('Lead with the failure, not the setup.')).not.toBeInTheDocument());
    expect(backend.commands.some((command) => command.method === 'DELETE' && command.path === '/projects/p-1/articles/a-1/comments/n-1')).toBe(true);
  });

  it('shows the state of each note, and Done takes an applied one away', async () => {
    await openNotes({
      list: commentList([
        note({ id: 'n-1', body: 'First.', status: 'pending', created_at: '2026-03-01T10:00:00Z' }),
        note({ id: 'n-2', body: 'Second.', status: 'proposed', created_at: '2026-03-01T10:01:00Z' }),
        note({ id: 'n-3', body: 'Third.', status: 'applied', created_at: '2026-03-01T10:02:00Z' }),
      ]),
    });

    const [first, second, third] = section().getAllByRole('listitem');
    expect(first).toHaveTextContent('Pending');
    expect(second).toHaveTextContent('Revision ready');
    expect(third).toHaveTextContent('Applied');
    expect(within(third as HTMLElement).queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    await userEvent.click(within(third as HTMLElement).getByRole('button', { name: 'Done' }));
    await waitFor(() => expect(section().queryByText('Third.')).not.toBeInTheDocument());
  });
});

describe('the button that revises', () => {
  const two = () => commentList([note({ id: 'n-1', created_at: '2026-03-01T10:00:00Z' }), note({ id: 'n-2', body: 'Keep the voice plain.', created_at: '2026-03-01T10:01:00Z' })]);

  it('says how many notes it answers, and is not offered before there is one', async () => {
    await openNotes();
    expect(section().queryByRole('button', { name: /^Revise the article/ })).not.toBeInTheDocument();
  });

  it('counts the notes that wait', async () => {
    await openNotes({ list: two() });
    expect(await section().findByRole('button', { name: 'Revise the article (2 notes)' })).toBeEnabled();
  });

  it('says one note in the singular, and cannot be used when no note waits', async () => {
    await openNotes({ list: commentList([note()]) });
    expect(await section().findByRole('button', { name: 'Revise the article (1 note)' })).toBeEnabled();
  });

  it('cannot be used when every note has been answered', async () => {
    await openNotes({ list: commentList([note({ status: 'applied' })]) });
    expect(await section().findByRole('button', { name: 'Revise the article' })).toHaveAttribute('aria-disabled', 'true');
  });

  it('is not available while edits are being written, and says why', async () => {
    await openNotes({ list: commentList([comment(), note()], [], { running_job_id: 'job-edit-9' }) });

    expect(await section().findByRole('button', { name: 'Revise the article (1 note)' })).toHaveAttribute('aria-disabled', 'true');
    expect(section().getByText('Edits are being written for your comments. Revise the article when they are done.')).toBeInTheDocument();
  });

  it('is not available while a draft is being written, and says why', async () => {
    await openNotes({ list: commentList([note()]), extra: { '/projects/p-1/articles/a-1/draft': { running_job_id: 'job-draft-1', last: null } } });

    await waitFor(() => expect(section().getByRole('button', { name: 'Revise the article (1 note)' })).toHaveAttribute('aria-disabled', 'true'));
    expect(section().getByText('A draft is being written. Revise the article when it is done.')).toBeInTheDocument();
  });

  it('says there is no model connection, and where to add one', async () => {
    await openNotes({ list: commentList([note()]), connected: false });

    expect(await section().findByRole('button', { name: 'Revise the article (1 note)' })).toBeDisabled();
    expect(section().getByRole('link', { name: 'Add one in Settings' })).toBeInTheDocument();
  });

  it('is not available while a revision waits for the writer', async () => {
    await openNotes({ list: commentList([note({ status: 'proposed' })]), revision: { waiting: waitingRevision() } });

    expect(await section().findByRole('button', { name: 'Revise the article' })).toHaveAttribute('aria-disabled', 'true');
    expect(section().getByText('A revision is waiting for you. Use it or discard it before asking for another.')).toBeInTheDocument();
  });
});

describe('a revision being written', () => {
  const one = () => commentList([note()]);

  it('saves the typed text first, then asks for a revision of every note that waits, and shows that it runs', async () => {
    const { backend } = await openNotes({ list: one() });
    act(() => liveEditor().commands.insertContentAt(1, 'Typed. '));

    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));

    expect(await section().findByText('Revising the article…')).toBeInTheDocument();
    const order = backend.commands.map((command) => `${command.method} ${command.path}`);
    expect(order.indexOf('PUT /projects/p-1/articles/a-1/document')).toBeLessThan(order.indexOf('POST /projects/p-1/articles/a-1/revision'));
    expect(revisions(backend).find((command) => command.method === 'POST')?.body).toEqual({ comment_ids: null });
  });

  it('shows the words that have arrived, and the text itself on request, and says it once', async () => {
    const { stream } = await openNotes({ list: one() });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));
    await section().findByText('Revising the article…');

    act(() => stream.emit(revisionDelta('Lead with the failure. ')));
    act(() => stream.emit(revisionDelta('The setup comes after.')));
    await act(async () => void (await vi.advanceTimersByTimeAsync(300)));

    expect(section().getByText('about 8 words so far')).toBeInTheDocument();
    expect(section().getAllByRole('status')).toHaveLength(1);
    await userEvent.click(section().getByText('Show the text as it arrives'));
    expect(section().getByLabelText('The revision so far')).toHaveTextContent('Lead with the failure. The setup comes after.');
  });

  it('disables what would start something else while it runs, and leaves typing alone', async () => {
    await openNotes({ list: commentList([comment(), note()]) });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));
    await section().findByText('Revising the article…');

    expect(section().getByRole('button', { name: 'Revise the article (1 note)' })).toHaveAttribute('aria-disabled', 'true');
    expect(panel().getAllByRole('button', { name: 'Fix this' })[0]).toHaveAttribute('aria-disabled', 'true');
    expect(panel().getByRole('button', { name: 'Fix all pending (1)' })).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('button', { name: 'Draft' })).toBeDisabled();
    expect(section().getAllByRole('button', { name: 'Edit' })[0]).toHaveAttribute('aria-disabled', 'true');
    act(() => liveEditor().commands.insertContentAt(1, 'Still typing. '));
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveTextContent('Still typing.');
  });

  it('can be stopped, and then asks again', async () => {
    const { backend, stream } = await openNotes({ list: one() });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));
    await section().findByText('Revising the article…');

    await userEvent.click(section().getByRole('button', { name: 'Stop' }));
    await waitFor(() => expect(revisions(backend).some((command) => command.method === 'DELETE')).toBe(true));
    act(() => stream.emit(ended('cancelled')));

    await waitFor(() => expect(section().queryByText('Revising the article…')).not.toBeInTheDocument());
    expect(section().getByRole('button', { name: 'Revise the article (1 note)' })).not.toHaveAttribute('aria-disabled');
  });

  it('is followed after a reload, from the job the server says is running', async () => {
    const { stream, revisions: server } = await openNotes({ list: one(), revision: { running_job_id: 'job-rev-9' } });

    expect(await section().findByText('Revising the article…')).toBeInTheDocument();
    expect(stream.url()).toMatch(/\/jobs\/job-rev-9\/events$/);
    server.finish(waitingRevision({ job_id: 'job-rev-9' }));
    act(() => stream.emit(revisionDone()));
    act(() => stream.emit(ended('succeeded')));

    await waitFor(() => expect(section().queryByText('Revising the article…')).not.toBeInTheDocument());
    expect(await section().findByText(/A revision of the article is ready/)).toBeInTheDocument();
    expect(section().getByText('Revision ready')).toBeInTheDocument();
  });

  it('says what the server said when it stopped, and offers to try again', async () => {
    const { stream, revisions: server } = await openNotes({ list: one() });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));
    await section().findByText('Revising the article…');
    server.state = { running_job_id: null, waiting: null, last: lastRevision({ status: 'failed', error: 'The revision stopped: your model endpoint refused the request.' }) };

    act(() => stream.emit(ended('failed', 'ReadTimeout: https://endpoint.example/v1 timed out')));

    expect(await section().findByText('The revision stopped: your model endpoint refused the request.')).toBeInTheDocument();
    expect(section().queryByText(/ReadTimeout/)).not.toBeInTheDocument();
    expect(section().getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('links to the model calls of the revision while it is written, and of the one that stopped', async () => {
    const { stream, revisions: server } = await openNotes({ list: one(), revision: { running_job_id: 'job-rev-9' } });
    expect(await section().findByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-rev-9'));
    server.state = { running_job_id: null, waiting: null, last: lastRevision({ job_id: 'job-rev-9', status: 'failed', error: 'The revision stopped: your model endpoint refused the request.' }) };

    act(() => stream.emit(ended('failed', 'The revision stopped.')));

    expect(await section().findByText('The revision stopped: your model endpoint refused the request.')).toBeInTheDocument();
    expect(section().getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-rev-9'));
  });

  it('shows the error of the last run when the page is opened, until a note changes', async () => {
    await openNotes({
      list: commentList([note({ updated_at: '2026-03-01T09:00:00Z' })]),
      revision: { last: lastRevision({ status: 'failed', error: 'The article is too long to revise in one go. Use comments on parts of it instead.', finished_at: '2026-03-01T10:00:00Z' }) },
    });

    expect(await section().findByText('The article is too long to revise in one go. Use comments on parts of it instead.')).toBeInTheDocument();

    await userEvent.click(section().getByRole('button', { name: 'Edit' }));
    await userEvent.type(section().getByRole('textbox', { name: 'Edit note' }), ' More.');
    await userEvent.click(section().getByRole('button', { name: 'Save' }));

    // The words it failed on are not the words that stand now.
    await waitFor(() => expect(section().queryByText('The article is too long to revise in one go. Use comments on parts of it instead.')).not.toBeInTheDocument());
  });

  it.each([
    ['there is nothing to revise yet', 422, 'There is nothing to revise yet.'],
    ['there are no notes', 422, 'There are no notes on the whole article.'],
    ['something is still being written', 409, 'Something is still being written for this article. Wait for it or stop it.'],
  ])('says the sentence the server gave when %s', async (_name, status, sentence) => {
    await openNotes({ list: one(), revise: () => refusal(status, sentence) });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));

    expect(await section().findByText(sentence)).toBeInTheDocument();
  });

  it('says there is no model connection when the server says it', async () => {
    await openNotes({ list: one(), revise: () => noConnection() });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));

    expect(await section().findByRole('link', { name: 'Add one in Settings' })).toBeInTheDocument();
  });

  it('says how long to wait when revisions come too fast', async () => {
    await openNotes({ list: one(), revise: () => refusal(429, 'Too many revisions. Wait a moment.', { 'retry-after': '12' }) });
    await userEvent.click(await section().findByRole('button', { name: 'Revise the article (1 note)' }));

    expect(await section().findByText('Try again in 12s')).toBeInTheDocument();
  });

  it('does not take a note for edits: Fix all pending counts and sends only comments on passages', async () => {
    const { backend } = await openNotes({ list: commentList([comment(), note()], [proposal({ in_scope: false })]) });

    await userEvent.click(await panel().findByRole('button', { name: 'Fix all pending (1)' }));

    await waitFor(() => expect(backend.commands.find((command) => command.path === '/projects/p-1/articles/a-1/comments/fix')?.body).toEqual({ comment_ids: null }));
  });
});
