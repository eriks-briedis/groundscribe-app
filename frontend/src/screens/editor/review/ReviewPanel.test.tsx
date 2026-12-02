import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { jobPlace } from '@/app/modelCallPlaces';
import { annotatedText, rangeOf, stubLayout } from '@/editor/testing';
import { noConnection, noContent, refusal, type RecordedRequest } from '@/test/backend';
import { comment, commentList, note as articleComment } from '@/test/comments';
import { commentedArticle, openWithComments, REVIEW_STARTED, type CommentsScreen } from '@/test/commentsScreen';
import { liveEditor } from '@/test/editorScreen';
import { ARTICLE } from '@/test/projects';
import { articleNote, review, reviewNote, reviewState } from '@/test/review';
import { stubWindowWidth } from '@/test/windowWidth';

import { newCommentId } from '../comments/commentId';

vi.mock('../comments/commentId');

const FIRST_ID = '00000000-0000-4000-8000-000000000001';
const SECOND_ID = '00000000-0000-4000-8000-000000000002';
const THIRD_ID = '00000000-0000-4000-8000-000000000003';

beforeEach(() => {
  stubLayout();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
  vi.mocked(newCommentId).mockReturnValueOnce(FIRST_ID).mockReturnValueOnce(SECOND_ID).mockReturnValueOnce(THIRD_ID);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const panel = () => within(screen.getByRole('region', { name: 'Notes from the editor' }));
const ended = (status: 'succeeded' | 'failed' | 'cancelled', message: string | null = null) => ({ event: 'job.status', data: { status, terminal: true, error_message: message } });
const reviewRequests = (backend: { commands: RecordedRequest[] }) => backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/review');
const decisions = (backend: { commands: RecordedRequest[] }) => backend.commands.filter((command) => command.path.startsWith('/projects/p-1/articles/a-1/review/notes/'));
const commentPuts = (backend: { commands: RecordedRequest[] }) => backend.commands.filter((command) => command.method === 'PUT' && command.path.startsWith('/projects/p-1/articles/a-1/comments/'));
const noteCard = (words: string) => screen.getAllByRole('listitem').find((item) => item.querySelector('.review-note__body')?.textContent === words) as HTMLElement;

async function openReview(setup: Parameters<typeof openWithComments>[0] = {}) {
  const opened = await openWithComments({ article: commentedArticle({}), review: { review: review() }, ...setup });
  await userEvent.click(await screen.findByRole('tab', { name: /^Review/ }));
  return opened;
}

describe('the tab', () => {
  it('counts the notes that wait, beside Evidence and Comments', async () => {
    await openWithComments({ review: { review: review({ notes: [reviewNote(), reviewNote({ id: 'v-2', status: 'discarded' }), articleNote()] }) } });

    expect(await screen.findByRole('tab', { name: 'Review · 2' })).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual(['Evidence', 'Comments · 0', 'Review · 2']);
  });

  it('says what a review is, and offers one, while the article has none', async () => {
    await openReview({ review: { review: null } });

    expect(await screen.findByRole('tab', { name: 'Review · 0' })).toBeInTheDocument();
    expect(panel().getByText(/Your model reads the article as an editor would/)).toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Review article' })).toBeEnabled();
  });
});

describe('a review that is finished', () => {
  it.each([
    ['ready', 'Ready to publish.'],
    ['nearly_ready', 'Nearly ready: a few things to settle first.'],
    ['not_ready', 'Not ready yet.'],
  ] as const)('says the verdict %s as a sentence, with the summary and when it was written', async (verdict, sentence) => {
    await openReview({ review: { review: review({ verdict, summary: 'It opens with the setup.' }) } });

    expect(await panel().findByText(sentence)).toBeInTheDocument();
    expect(panel().getByText('It opens with the setup.')).toBeInTheDocument();
    expect(panel().getByText(/^Written /)).toBeInTheDocument();
    expect(panel().queryByText(/The article has changed since this review/)).not.toBeInTheDocument();
  });

  it('says that the article has changed since it was written', async () => {
    await openReview({ review: { review: review({ current_revision_ordinal: 5 }) } });

    expect(await panel().findByText(/The article has changed since this review\./)).toBeInTheDocument();
  });

  it('says the line the editor was given', async () => {
    await openReview({ review: { review: review({ brief: 'For engineers.' }) } });

    expect(await panel().findByText(/Your line for the editor: For engineers\./)).toBeInTheDocument();
  });

  it('shows each open note with its kind, its passage, its words and what can be done with it', async () => {
    await openReview();

    const cards = (await panel().findAllByRole('listitem')).filter((item) => item.classList.contains('review-note'));
    expect(cards).toHaveLength(3);
    const first = within(cards[0] as HTMLElement);
    expect(first.getByText('Clarity')).toBeInTheDocument();
    expect(first.getByRole('button', { name: 'On: We moved the suite.' })).toBeInTheDocument();
    expect(first.getByText('Say who this is for before the first figure.')).toBeInTheDocument();
    expect(first.getAllByRole('button').map((button) => button.textContent)).toEqual(['On: We moved the suite.', 'Accept', 'Adjust', 'Discard']);
    const whole = within(cards[2] as HTMLElement);
    expect(whole.getByText('Structure')).toBeInTheDocument();
    expect(whole.getByText('On the whole article')).toBeInTheDocument();
    expect(whole.queryByRole('button', { name: /^On:/ })).not.toBeInTheDocument();
  });

  it('says so when the editor had no notes', async () => {
    await openReview({ review: { review: review({ verdict: 'ready', notes: [] }) } });

    expect(await panel().findByRole('heading', { name: 'No notes' })).toBeInTheDocument();
    expect(panel().queryByRole('button', { name: /^Accept all/ })).not.toBeInTheDocument();
  });

  it('scrolls to the passage of a note and draws it, and says so when the passage is gone', async () => {
    await openReview({ review: { review: review({ notes: [reviewNote(), reviewNote({ id: 'v-2', quote: 'Gone words.', target: { kind: 'range', block_id: 'next', start: 0, end: 11, quote: 'Gone words.', code: false } })] }) } });

    await userEvent.click(await panel().findByRole('button', { name: 'On: We moved the suite.' }));

    expect(document.querySelector('.passage-flash')).toHaveTextContent('We moved the suite.');
    expect(noteCard('Say who this is for before the first figure.')).toHaveAttribute('aria-current', 'true');
    await act(async () => void (await vi.advanceTimersByTimeAsync(3000)));
    expect(document.querySelector('.passage-flash')).toBeNull();

    await userEvent.click(panel().getByRole('button', { name: 'On: Gone words.' }));
    expect(await panel().findByText('This passage is not in the article any more.')).toBeInTheDocument();
  });
});

describe('accepting a note about a passage', () => {
  it('marks the passage, makes the comment with the note\'s words, and then tells the server which comment it is', async () => {
    const { backend } = await openReview();

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(commentPuts(backend)[0]).toMatchObject({ path: `/projects/p-1/articles/a-1/comments/${FIRST_ID}`, body: { body: 'Say who this is for before the first figure.', quote: 'We moved the suite.', scope: 'selection' } });
    expect(decisions(backend)[0]).toMatchObject({ path: '/projects/p-1/articles/a-1/review/notes/v-1/decision', body: { decision: 'accepted', comment_id: FIRST_ID } });
    expect(annotatedText(liveEditor())).toContain(`We moved the suite.{${FIRST_ID}}`);
    expect(await panel().findByRole('button', { name: '1 accepted' })).toBeInTheDocument();
    expect(panel().queryByText('Say who this is for before the first figure.')).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Review · 2' })).toBeInTheDocument();
  });

  it('appears at once as a comment, beside the text and in the Comments tab', async () => {
    await openReview();

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));

    expect(await screen.findByRole('tab', { name: 'Comments · 1' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    expect(await screen.findByText('Say who this is for before the first figure.')).toBeInTheDocument();
  });

  it('finds the passage where it has moved to in its block, and in another block', async () => {
    const moved = reviewNote({ target: { kind: 'range', block_id: 'intro', start: 40, end: 59, quote: 'We moved the suite.', code: false } });
    const elsewhere = reviewNote({ id: 'v-2', quote: 'The old index passed 8 of 10.', target: { kind: 'range', block_id: 'intro', start: 0, end: 29, quote: 'The old index passed 8 of 10.', code: false } });
    await openReview({ review: { review: review({ notes: [moved, elsewhere] }) } });

    await userEvent.click(await panel().findByRole('button', { name: 'Accept all (2)' }));

    await waitFor(() => expect(annotatedText(liveEditor()).join('')).toContain(`The old index passed 8 of 10.{${SECOND_ID}}`));
    expect(annotatedText(liveEditor())).toContain(`We moved the suite.{${FIRST_ID}}`);
  });

  it('takes the mark and the comment back when the server cannot be told, and says why', async () => {
    const { backend, reviews } = await openReview();
    reviews.decide = () => ({ status: 409, detail: 'This note has been decided already.' });

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));

    expect(await panel().findByText('This note has been decided already.')).toBeInTheDocument();
    await waitFor(() => expect(backend.commands.some((command) => command.method === 'DELETE' && command.path === `/projects/p-1/articles/a-1/comments/${FIRST_ID}`)).toBe(true));
    expect(annotatedText(liveEditor()).join('')).not.toContain('{0000');
    expect(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' })).toBeInTheDocument();
  });

  it('takes the mark out and says why when the comment could not be made', async () => {
    const { backend } = await openReview({ extra: { [`/projects/p-1/articles/a-1/comments/${FIRST_ID}`]: () => refusal(409, 'An article can hold 200 comments.') } });

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));

    expect(await panel().findByText('An article can hold 200 comments.')).toBeInTheDocument();
    expect(annotatedText(liveEditor()).join('')).not.toContain('{0000');
    expect(decisions(backend)).toHaveLength(0);
  });

  it('offers to keep the note on the whole article, or to discard it, when the passage is gone', async () => {
    const gone = reviewNote({ quote: 'Gone words.', target: { kind: 'range', block_id: 'next', start: 0, end: 11, quote: 'Gone words.', code: false } });
    const { backend } = await openReview({ review: { review: review({ notes: [gone] }) } });

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));

    const card = within(noteCard('Say who this is for before the first figure.'));
    expect(await card.findByText('This passage is not in the article any more.')).toBeInTheDocument();
    expect(card.getByRole('button', { name: 'Accept' })).toBeInTheDocument();
    expect(commentPuts(backend)).toHaveLength(0);
    expect(annotatedText(liveEditor()).join('')).not.toContain('{0000');

    await userEvent.click(card.getByRole('button', { name: 'Keep as a note on the whole article' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(commentPuts(backend)[0]?.body).toEqual({ body: 'About "Gone words.": Say who this is for before the first figure.', scope: 'article', quote: '' });
    expect(decisions(backend)[0]?.body).toEqual({ decision: 'accepted', comment_id: commentPuts(backend)[0]?.path.split('/').pop() });
  });

  it('discards a note whose passage is gone', async () => {
    const gone = reviewNote({ quote: 'Gone words.', target: { kind: 'range', block_id: 'next', start: 0, end: 11, quote: 'Gone words.', code: false } });
    const { backend } = await openReview({ review: { review: review({ notes: [gone] }) } });
    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));

    await userEvent.click(await within(noteCard('Say who this is for before the first figure.')).findByRole('button', { name: 'Discard' }));

    await waitFor(() => expect(decisions(backend)[0]?.body).toMatchObject({ decision: 'discarded' }));
  });
});

describe('accepting a note about the whole article', () => {
  it('makes a note on the whole article, with no passage, and tells the server', async () => {
    const { backend } = await openReview();

    await userEvent.click(within(noteCard('Open with what went wrong, not with the setup.')).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(commentPuts(backend)[0]).toMatchObject({ path: `/projects/p-1/articles/a-1/comments/${FIRST_ID}`, body: { body: 'Open with what went wrong, not with the setup.', scope: 'article', quote: '' } });
    expect(decisions(backend)[0]?.body).toEqual({ decision: 'accepted', comment_id: FIRST_ID });
    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    expect(await screen.findByRole('list', { name: 'Notes on the whole article' })).toHaveTextContent('Open with what went wrong, not with the setup.');
  });
});

describe('adjusting a note', () => {
  it('makes the comment with the changed words, in place, and gives the change up on Escape', async () => {
    const { backend } = await openReview();
    const card = () => within(noteCard('Say who this is for before the first figure.'));

    await userEvent.click(card().getByRole('button', { name: 'Adjust' }));
    const field = card().getByRole('textbox', { name: 'Adjust the clarity note' });
    expect(field).toHaveFocus();
    expect(field).toHaveValue('Say who this is for before the first figure.');
    expect(card().getByText('Saving accepts the note with these words.')).toBeInTheDocument();
    await userEvent.type(field, ' Name the reader.{Escape}');

    expect(card().queryByRole('textbox')).not.toBeInTheDocument();
    expect(decisions(backend)).toHaveLength(0);

    await userEvent.click(card().getByRole('button', { name: 'Adjust' }));
    await userEvent.type(card().getByRole('textbox', { name: 'Adjust the clarity note' }), ' Name the reader.');
    await userEvent.click(card().getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(commentPuts(backend)[0]?.body).toMatchObject({ body: 'Say who this is for before the first figure. Name the reader.', quote: 'We moved the suite.', scope: 'selection' });
    expect(decisions(backend)[0]?.body).toMatchObject({ decision: 'accepted', comment_id: FIRST_ID });
  });

  it('does not accept words that are the same as they were', async () => {
    await openReview();

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Adjust' }));

    expect(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Save' })).toBeDisabled();
  });
});

describe('discarding a note', () => {
  it('tells the server, and folds the note into the line of what was decided', async () => {
    const { backend } = await openReview();

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Discard' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(decisions(backend)[0]).toMatchObject({ path: '/projects/p-1/articles/a-1/review/notes/v-1/decision', body: { decision: 'discarded', comment_id: null } });
    expect(commentPuts(backend)).toHaveLength(0);
    expect(await panel().findByRole('button', { name: '1 discarded' })).toBeInTheDocument();
    expect(panel().queryByText('Say who this is for before the first figure.')).not.toBeInTheDocument();
  });

  it('moves the keyboard to the next note', async () => {
    await openReview();

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Discard' }));

    await waitFor(() => expect(within(noteCard('Cut the repeated word.')).getAllByRole('button')[0]).toHaveFocus());
  });
});

describe('the notes that were decided', () => {
  const decided = () => review({ notes: [reviewNote({ status: 'accepted', comment_id: 'm-1' }), reviewNote({ id: 'v-2', kind: 'accuracy', body: 'Give the source of the pass count.', status: 'discarded' }), articleNote()] });

  it('are folded into one line that opens them, each with Undo', async () => {
    await openReview({ review: { review: decided() }, list: commentList([comment()]) });

    const toggle = await panel().findByRole('button', { name: '1 accepted, 1 discarded' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(panel().queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument();

    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(within(panel().getByRole('list', { name: 'Decided notes' })).getAllByRole('button', { name: 'Undo' })).toHaveLength(2);
    expect(panel().getByText('Accepted')).toBeInTheDocument();
    expect(panel().getByText('Discarded')).toBeInTheDocument();
  });

  it('takes the comment out of the article again when an accepted note is undone and nothing was done to the comment', async () => {
    const { backend } = await openReview({ review: { review: decided() }, list: commentList([comment()]) });
    await userEvent.click(await panel().findByRole('button', { name: '1 accepted, 1 discarded' }));

    await userEvent.click(within(panel().getByRole('list', { name: 'Decided notes' })).getAllByRole('button', { name: 'Undo' })[0] as HTMLElement);

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(backend.commands.find((command) => command.method === 'DELETE' && command.path === '/projects/p-1/articles/a-1/comments/m-1')).toBeDefined();
    expect(decisions(backend)[0]?.body).toEqual({ decision: 'reopened', comment_id: null });
    expect(await panel().findByText('Say who this is for before the first figure.')).toBeInTheDocument();
  });

  it('leaves a comment that was worked on, or removed, alone when an accepted note is undone', async () => {
    const { backend } = await openReview({ review: { review: decided() }, list: commentList([comment({ status: 'proposed' })]) });
    await userEvent.click(await panel().findByRole('button', { name: '1 accepted, 1 discarded' }));

    await userEvent.click(within(panel().getByRole('list', { name: 'Decided notes' })).getAllByRole('button', { name: 'Undo' })[0] as HTMLElement);

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(backend.commands.some((command) => command.method === 'DELETE' && command.path.startsWith('/projects/p-1/articles/a-1/comments/'))).toBe(false);
  });

  it('says that the comment of an accepted note has been removed, and undoes it without removing anything', async () => {
    const { backend } = await openReview({ review: { review: decided() }, list: commentList([]) });
    await userEvent.click(await panel().findByRole('button', { name: '1 accepted, 1 discarded' }));

    expect(await panel().findByText('The comment it made has been removed.')).toBeInTheDocument();
    await userEvent.click(within(panel().getByRole('list', { name: 'Decided notes' })).getAllByRole('button', { name: 'Undo' })[0] as HTMLElement);

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(backend.commands.some((command) => command.method === 'DELETE')).toBe(false);
  });

  it('still names the kind of a note an earlier review stored as accuracy, and an open one is acted on as any other', async () => {
    const { backend } = await openReview({ review: { review: review({ notes: [reviewNote({ kind: 'accuracy', body: 'Give the source of the pass count.' })] }) } });

    const card = within(noteCard('Give the source of the pass count.'));
    expect(card.getByText('Accuracy')).toBeInTheDocument();
    await userEvent.click(card.getByRole('button', { name: 'Discard' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    await userEvent.click(await panel().findByRole('button', { name: '1 discarded' }));
    expect(within(panel().getByRole('list', { name: 'Decided notes' })).getByText('Accuracy')).toBeInTheDocument();
  });

  it('names the kind of a note about the language as Language', async () => {
    await openReview({ review: { review: review({ notes: [reviewNote({ kind: 'language', body: 'Cut the repeated word.' })] }) } });

    await panel().findByText('Cut the repeated word.');
    expect(within(noteCard('Cut the repeated word.')).getByText('Language')).toBeInTheDocument();
  });

  it('opens a discarded note again', async () => {
    const { backend } = await openReview({ review: { review: decided() } });
    await userEvent.click(await panel().findByRole('button', { name: '1 accepted, 1 discarded' }));

    await userEvent.click(within(panel().getByRole('list', { name: 'Decided notes' })).getAllByRole('button', { name: 'Undo' })[1] as HTMLElement);

    await waitFor(() => expect(decisions(backend)[0]).toMatchObject({ path: '/projects/p-1/articles/a-1/review/notes/v-2/decision', body: { decision: 'reopened' } }));
    expect(await panel().findByText('Give the source of the pass count.')).toBeInTheDocument();
  });
});

describe('accepting all', () => {
  it('makes a comment of every open note, in order, and says how many', async () => {
    const { backend } = await openReview();

    await userEvent.click(await panel().findByRole('button', { name: 'Accept all (3)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(3));
    expect(commentPuts(backend).map(({ body }) => (body as { scope: string }).scope)).toEqual(['selection', 'selection', 'article']);
    expect(decisions(backend).map(({ path }) => path.split('/')[7])).toEqual(['v-1', 'v-2', 'v-9']);
    expect(await panel().findByText('3 notes accepted as comments.')).toBeInTheDocument();
    expect(await panel().findByRole('button', { name: '3 accepted' })).toBeInTheDocument();
    expect(panel().queryByRole('button', { name: /^Accept all/ })).not.toBeInTheDocument();
  });

  it('reports the notes whose passage could not be placed, and leaves them open', async () => {
    const gone = reviewNote({ id: 'v-2', quote: 'Gone words.', target: { kind: 'range', block_id: 'next', start: 0, end: 11, quote: 'Gone words.', code: false } });
    const { backend } = await openReview({ review: { review: review({ notes: [reviewNote(), gone, articleNote()] }) } });

    await userEvent.click(await panel().findByRole('button', { name: 'Accept all (3)' }));

    expect(await panel().findByText(/^2 notes accepted as comments\. 1 could not be placed: its passage is not in the article any more\./)).toBeInTheDocument();
    expect(decisions(backend)).toHaveLength(2);
    const left = within(screen.getAllByRole('listitem').find((item) => item.getAttribute('data-note-id') === 'v-2') as HTMLElement);
    expect(left.getByRole('button', { name: 'Keep as a note on the whole article' })).toBeInTheDocument();
    expect(left.getByRole('button', { name: 'Accept' })).toBeInTheDocument();
    await waitFor(() => expect(document.querySelectorAll('.review-note')).toHaveLength(1));
  });
});

describe('asking for a review', () => {
  it('is a button in the header, which opens a form with the kept line, what is sent, and Start', async () => {
    await openWithComments({ review: { brief: 'For engineers.' } });

    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));

    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));
    expect(dialog.getByRole('textbox', { name: /A line for your editor/ })).toHaveValue('For engineers.');
    expect(dialog.getByText('Sends the article and this line to your model endpoint. Nothing changes in the article.')).toBeInTheDocument();
    expect(dialog.getByRole('button', { name: 'Start review' })).toBeEnabled();
  });

  it('saves the article, starts the review with the line, closes the form and shows the review being read', async () => {
    const { backend } = await openWithComments();
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    await userEvent.type(dialog.getByRole('textbox', { name: /A line for your editor/ }), '  Be strict about length.');
    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    expect(await panel().findByText('Reviewing the article…')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(reviewRequests(backend).find((command) => command.method === 'POST')?.body).toEqual({ brief: 'Be strict about length.', fresh: false });
    expect(screen.getByRole('tab', { name: /^Review/ })).toHaveAttribute('aria-selected', 'true');
    expect(panel().getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
  });

  it('sends an empty line to clear the one that was kept', async () => {
    const { backend } = await openWithComments({ review: { brief: 'For engineers.' } });
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    await userEvent.clear(dialog.getByRole('textbox', { name: /A line for your editor/ }));
    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    await waitFor(() => expect(reviewRequests(backend).find((command) => command.method === 'POST')?.body).toEqual({ brief: '', fresh: false }));
  });

  it('says what the server said when it refuses, and keeps the form open', async () => {
    await openWithComments({ startReview: () => refusal(422, 'The line for the editor can be 500 characters at most.') });
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    expect(await dialog.findByText('The line for the editor can be 500 characters at most.')).toBeInTheDocument();
    expect(screen.getByRole('dialog', { name: 'Review the article' })).toBeInTheDocument();
  });

  it('says how long to wait when reviews come too fast', async () => {
    await openWithComments({ startReview: () => refusal(429, 'Too many reviews. Wait a moment.', { 'retry-after': '20' }) });
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    expect(await dialog.findByRole('timer')).toHaveTextContent('Try again in 20 s');
  });

  it('says there is no model connection when the server says so, and gives the way to Settings', async () => {
    await openWithComments({ startReview: () => noConnection() });
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    expect(await dialog.findByText(/Reviewing needs a model connection\./)).toBeInTheDocument();
    expect(dialog.getByRole('link', { name: 'Add one in Settings' })).toBeInTheDocument();
    expect(dialog.getByRole('button', { name: 'Start review' })).toBeDisabled();
  });

  it('is disabled, with the reason, while there is no model connection', async () => {
    await openWithComments({ connected: false });

    const button = await screen.findByRole('button', { name: 'Review article' });
    await waitFor(() => expect(button).toBeDisabled());
    expect(button).toHaveAttribute('title', 'Reviewing needs a model connection. Add one in Settings.');
  });

  it('is disabled, with the reason, while the whole article is being revised', async () => {
    await openWithComments({ revision: { running_job_id: 'job-rev-9' } });

    const button = await screen.findByRole('button', { name: 'Review article' });
    await waitFor(() => expect(button).toBeDisabled());
    expect(button).toHaveAttribute('title', 'The article is being revised. Review it when that is done.');
  });

  it('says in the panel why it cannot be asked for, and keeps the line to the form', async () => {
    await openReview({ review: { review: null }, connected: false });

    await waitFor(() => expect(panel().getByRole('button', { name: 'Review article' })).toBeDisabled());
    expect(panel().getByText(/Reviewing needs a model connection\./)).toBeInTheDocument();
  });

  it('says nothing of earlier rounds in the first round, and sends the article and the line alone', async () => {
    await openWithComments();
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));

    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    expect(dialog.getByText('Sends the article and this line to your model endpoint. Nothing changes in the article.')).toBeInTheDocument();
    expect(dialog.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(dialog.queryByText(/The editor is told what it noted before/)).not.toBeInTheDocument();
  });

  it('says from the second round on that the editor is told what it noted and what was decided, and sends that', async () => {
    const { backend } = await openReview();
    await userEvent.click(await panel().findByRole('button', { name: 'Review again' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    expect(dialog.getByText('Sends the article, this line and the notes of earlier rounds with what you decided about them to your model endpoint. Nothing changes in the article.')).toBeInTheDocument();
    expect(dialog.getByText(/The editor is told what it noted before and what you did with it/)).toBeInTheDocument();
    expect(dialog.getByRole('checkbox', { name: 'Start over, without the earlier rounds' })).not.toBeChecked();
    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    await waitFor(() => expect(reviewRequests(backend).find((command) => command.method === 'POST')?.body).toEqual({ brief: null, fresh: false }));
  });

  it('starts over when asked to: the editor is not told of the rounds, and the earlier ones are replaced', async () => {
    const { backend } = await openReview();
    await userEvent.click(await panel().findByRole('button', { name: 'Review again' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Review the article' }));

    await userEvent.click(dialog.getByRole('checkbox', { name: 'Start over, without the earlier rounds' }));

    expect(dialog.getByText('Sends the article and this line to your model endpoint. Nothing changes in the article.')).toBeInTheDocument();
    expect(dialog.getByText(/The earlier rounds are replaced when the new review is done, and this one is round 1 again/)).toBeInTheDocument();
    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));
    await waitFor(() => expect(reviewRequests(backend).find((command) => command.method === 'POST')?.body).toEqual({ brief: null, fresh: true }));
  });
});

describe('while the model reads', () => {
  it('shows that it does, with a way to cancel, and holds back what would write at the same time', async () => {
    const { backend, stream } = await openReview({ review: { running: { job_id: 'job-review-9' } }, list: commentList([comment(), articleComment()]) });

    expect(await panel().findByText('Reviewing the article…')).toBeInTheDocument();
    expect(stream.url()).toMatch(/\/jobs\/job-review-9\/events$/);
    expect(panel().queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Review article' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Draft' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Draft' })).toHaveAttribute('title', 'The article is being reviewed. A draft can be written when that is over.');

    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    const comments = within(screen.getByRole('region', { name: 'Comments' }));
    expect(comments.getAllByRole('button', { name: 'Fix this' })[0]).toHaveAttribute('aria-disabled', 'true');
    expect(comments.getByRole('button', { name: 'Fix all pending (1)' })).toHaveAttribute('aria-disabled', 'true');
    expect(comments.getByRole('button', { name: 'Revise the article (1 note)' })).toHaveAttribute('aria-disabled', 'true');
    expect(comments.getByText('The article is being reviewed. Revise it when that is done.')).toBeInTheDocument();
    expect(reviewRequests(backend).filter((command) => command.method === 'POST')).toHaveLength(0);
  });

  it('is stopped from the panel, and the review the article had comes back', async () => {
    const { backend, stream, reviews } = await openReview({ review: { running: { job_id: 'job-review-9' }, review: review() } });
    await panel().findByText('Reviewing the article…');

    await userEvent.click(panel().getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(reviewRequests(backend).some((command) => command.method === 'DELETE')).toBe(true));
    reviews.state = { ...reviews.state, running: null };
    act(() => stream.emit(ended('cancelled')));

    await waitFor(() => expect(panel().queryByText('Reviewing the article…')).not.toBeInTheDocument());
    expect(await panel().findByText('Nearly ready: a few things to settle first.')).toBeInTheDocument();
    expect(panel().queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows the new review when it is done', async () => {
    const { stream, reviews } = await openReview({ review: { running: { job_id: 'job-review-9' }, review: null } });
    await panel().findByText('Reviewing the article…');

    reviews.state = reviewState({ review: review({ verdict: 'not_ready' }) });
    act(() => stream.emit({ event: 'review.done', data: { payload: { verdict: 'not_ready', notes: 3, unplaced: 0 } } }));
    act(() => stream.emit(ended('succeeded')));

    expect(await panel().findByText('Not ready yet.')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Review · 3' })).toBeInTheDocument();
  });

  it('links to the model calls of the review that is being read, and of the one that has just ended', async () => {
    const { stream, reviews } = await openReview({ review: { running: { job_id: 'job-review-9' }, review: null } });
    await panel().findByText('Reviewing the article…');
    expect(panel().getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-review-9'));

    reviews.state = reviewState({ review: review({ verdict: 'not_ready' }) });
    act(() => stream.emit(ended('succeeded')));

    expect(await panel().findByText('Not ready yet.')).toBeInTheDocument();
    expect(panel().getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-review-9'));
  });

  it('has no link under the old review after a run that was stopped: that run wrote nothing', async () => {
    const { backend, stream, reviews } = await openReview({ review: { running: { job_id: 'job-review-9' }, review: review() } });
    await panel().findByText('Reviewing the article…');
    expect(panel().getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-review-9'));

    await userEvent.click(panel().getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(reviewRequests(backend).some((command) => command.method === 'DELETE')).toBe(true));
    reviews.state = { ...reviews.state, running: null };
    act(() => stream.emit(ended('cancelled')));

    expect(await panel().findByText('Nearly ready: a few things to settle first.')).toBeInTheDocument();
    expect(panel().queryByRole('link', { name: 'Show model calls' })).not.toBeInTheDocument();
  });

  it('has no link for a review that was written before this page was opened: its job is not known', async () => {
    await openReview({ review: { review: review() } });

    expect(await panel().findByText('Nearly ready: a few things to settle first.')).toBeInTheDocument();
    expect(panel().queryByRole('link', { name: 'Show model calls' })).not.toBeInTheDocument();
  });

  it('says why it stopped, in the server\'s sentence, while the page is open', async () => {
    const { stream } = await openReview({ review: { running: { job_id: 'job-review-9' }, review: null } });
    await panel().findByText('Reviewing the article…');

    act(() => stream.emit(ended('failed', 'The review stopped: your model endpoint refused the request.')));

    expect(await panel().findByText('The review stopped: your model endpoint refused the request.')).toBeInTheDocument();
    expect(panel().getByRole('button', { name: 'Review article' })).toBeEnabled();
    expect(panel().getByRole('link', { name: 'Show model calls' })).toHaveAttribute('href', jobPlace(ARTICLE, 'job-review-9'));
  });
});

describe('where there is no column for it', () => {
  it('opens as a sheet from the menu, with a way to ask for a review', async () => {
    stubWindowWidth(390);
    await openWithComments({ review: { review: review() } });

    await userEvent.click(await screen.findByRole('button', { name: 'More' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Review · 3' }));

    const sheet = within(await screen.findByRole('dialog', { name: 'Review' }));
    expect(sheet.getByText('Nearly ready: a few things to settle first.')).toBeInTheDocument();
    expect(sheet.getAllByRole('button', { name: 'Accept' })).toHaveLength(3);
  });

  it('asks for a review from the menu', async () => {
    stubWindowWidth(390);
    await openWithComments();

    await userEvent.click(await screen.findByRole('button', { name: 'More' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Review article' }));

    expect(await screen.findByRole('dialog', { name: 'Review the article' })).toBeInTheDocument();
  });
});

describe('a passage that is gone', () => {
  const gone = () => act(() => void liveEditor().commands.deleteRange(rangeOf(liveEditor(), 'We moved the suite.')));
  const back = () => act(() => void liveEditor().commands.undo());
  const first = () => within(noteCard('Say who this is for before the first figure.'));

  it('is looked for again when Accept is pressed, so that text that comes back lets the note be accepted', async () => {
    const { backend } = await openReview({ review: { review: review({ notes: [reviewNote()] }) } });
    gone();

    await userEvent.click(first().getByRole('button', { name: 'Accept' }));
    expect(await first().findByText('This passage is not in the article any more.')).toBeInTheDocument();
    expect(first().getByRole('button', { name: 'Accept' })).toBeInTheDocument();
    expect(decisions(backend)).toHaveLength(0);

    back();
    await userEvent.click(first().getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(annotatedText(liveEditor())).toContain(`We moved the suite.{${SECOND_ID}}`);
  });

  it('is forgotten when the passage is shown again', async () => {
    await openReview({ review: { review: review({ notes: [reviewNote()] }) } });
    gone();
    await userEvent.click(first().getByRole('button', { name: 'On: We moved the suite.' }));
    expect(await first().findByText('This passage is not in the article any more.')).toBeInTheDocument();

    back();
    await userEvent.click(first().getByRole('button', { name: 'On: We moved the suite.' }));

    await waitFor(() => expect(first().queryByText('This passage is not in the article any more.')).not.toBeInTheDocument());
    expect(document.querySelector('.passage-flash')).toHaveTextContent('We moved the suite.');
  });

  it('is looked for again by Accept all, which leaves the note open while the text is missing and accepts it when it is back', async () => {
    const { backend } = await openReview({ review: { review: review({ notes: [reviewNote(), articleNote()] }) } });
    gone();

    await userEvent.click(await panel().findByRole('button', { name: 'Accept all (2)' }));
    expect(await panel().findByText(/^1 note accepted as a comment\. 1 could not be placed/)).toBeInTheDocument();

    back();
    await userEvent.click(await panel().findByRole('button', { name: 'Accept all (1)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(2));
    expect(await panel().findByText('1 note accepted as a comment.')).toBeInTheDocument();
  });

  it('is not what an article that is not open yet means, and a note kept on the whole article stays inside what a comment holds', async () => {
    const long = 'x'.repeat(1990);
    const missing = reviewNote({ body: long, quote: 'Gone words.', target: { kind: 'range', block_id: 'next', start: 0, end: 11, quote: 'Gone words.', code: false } });
    const { backend } = await openReview({ review: { review: review({ notes: [missing] }) } });
    await userEvent.click(within(noteCard(long)).getByRole('button', { name: 'Accept' }));

    await userEvent.click(await within(noteCard(long)).findByRole('button', { name: 'Keep as a note on the whole article' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    expect(commentPuts(backend)[0]?.body).toEqual({ body: long, scope: 'article', quote: '' });
  });
});

describe('the line for the editor', () => {
  const startFrom = async (setup: Parameters<typeof openWithComments>[0] = {}) => {
    const opened = await openWithComments(setup);
    await userEvent.click(await screen.findByRole('button', { name: 'Review article' }));
    return { ...opened, dialog: within(await screen.findByRole('dialog', { name: 'Review the article' })) };
  };
  const posts = (backend: { commands: RecordedRequest[] }) => reviewRequests(backend).filter((command) => command.method === 'POST');

  it('is not sent when the writer has not touched it, so that the one that is kept is used', async () => {
    const { backend, dialog } = await startFrom({ review: { brief: 'For engineers.' } });
    expect(await dialog.findByRole('textbox', { name: /A line for your editor/ })).toHaveValue('For engineers.');

    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toEqual({ brief: null, fresh: false });
  });

  it('is not sent, and so not erased, when the state of the review could not be read', async () => {
    const { backend, dialog } = await startFrom({
      extra: { '/projects/p-1/articles/a-1/review': (request: RecordedRequest) => (request.method === 'GET' ? refusal(500, 'Broken.') : request.method === 'POST' ? new Response(JSON.stringify({ job_id: 'job-review-1' }), { status: 202 }) : noContent()) },
    });

    await userEvent.click(dialog.getByRole('button', { name: 'Start review' }));

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toEqual({ brief: null, fresh: false });
  });

  it('shows the kept line when it arrives after the form was opened, unless the writer has typed', async () => {
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    const state = reviewState({ brief: 'For engineers.' });
    const { dialog } = await startFrom({
      review: state,
      extra: {
        '/projects/p-1/articles/a-1/review': async (request: RecordedRequest) => {
          if (request.method !== 'GET') return REVIEW_STARTED();
          await held;
          return structuredClone(state);
        },
      },
    });
    const field = dialog.getByRole('textbox', { name: /A line for your editor/ });
    expect(field).toHaveValue('');

    release();
    await waitFor(() => expect(field).toHaveValue('For engineers.'));

    await userEvent.type(field, ' Shorter.');
    expect(field).toHaveValue('For engineers. Shorter.');
  });

  it('is not sent again by Enter while the writer is told to wait', async () => {
    const { backend, dialog } = await startFrom({ startReview: () => refusal(429, 'Too many reviews. Wait a moment.', { 'retry-after': '20' }) });
    const field = dialog.getByRole('textbox', { name: /A line for your editor/ });
    await userEvent.type(field, 'Be brief.{Enter}');
    expect(await dialog.findByRole('timer')).toBeInTheDocument();
    expect(posts(backend)).toHaveLength(1);

    await userEvent.type(field, '{Enter}');
    await act(async () => void (await vi.advanceTimersByTimeAsync(500)));

    expect(posts(backend)).toHaveLength(1);
  });
});

describe('undoing at once', () => {
  it('leaves no comment and no mark when Undo is pressed right after Accept, before the comments have been read again', async () => {
    let release: () => void = () => undefined;
    let hold: Promise<void> | null = null;
    let opened: CommentsScreen | null = null;
    const read = async () => {
      if (hold !== null) await hold;
      return structuredClone(opened?.server.list ?? commentList());
    };
    opened = await openReview({ extra: { '/projects/p-1/articles/a-1/comments': read } });
    const { backend } = opened;
    hold = new Promise<void>((resolve) => {
      release = resolve;
    });

    await userEvent.click(within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(decisions(backend)).toHaveLength(1));
    await userEvent.click(await panel().findByRole('button', { name: '1 accepted' }));
    await userEvent.click(within(panel().getByRole('list', { name: 'Decided notes' })).getByRole('button', { name: 'Undo' }));
    release();

    await waitFor(() => expect(decisions(backend)).toHaveLength(2));
    expect(decisions(backend)[1]?.body).toEqual({ decision: 'reopened', comment_id: null });
    expect(backend.commands.some((command) => command.method === 'DELETE' && command.path === `/projects/p-1/articles/a-1/comments/${FIRST_ID}`)).toBe(true);
    expect(opened.server.list.comments).toHaveLength(0);
    expect(annotatedText(liveEditor()).join('')).not.toContain('{0000');
  });
});

describe('where the keyboard is', () => {
  it('stays in the article when a review finishes meanwhile', async () => {
    const { stream, reviews } = await openReview({ review: { running: { job_id: 'job-review-9' }, review: null } });
    await panel().findByText('Reviewing the article…');
    act(() => screen.getByRole('textbox', { name: 'Article' }).focus());
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();

    reviews.state = reviewState({ review: review() });
    act(() => stream.emit(ended('succeeded')));

    expect(await panel().findByText('Nearly ready: a few things to settle first.')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });

  it('follows a note that was decided with the keyboard, but not one that was decided with it elsewhere', async () => {
    await openReview();
    within(noteCard('Say who this is for before the first figure.')).getByRole('button', { name: 'Accept' }).focus();

    await userEvent.keyboard('{Enter}');

    await waitFor(() => expect(within(noteCard('Cut the repeated word.')).getAllByRole('button')[0]).toHaveFocus());
  });
});

describe('the count', () => {
  it('is not shown while a review is being written, which replaces the notes, in the tab or the menu', async () => {
    await openReview({ review: { running: { job_id: 'job-review-9' }, review: review() } });

    expect(await screen.findByRole('tab', { name: 'Review', selected: true })).toBeInTheDocument();
  });

  it('is not shown in the menu of a phone while a review is being written', async () => {
    stubWindowWidth(390);
    await openWithComments({ review: { running: { job_id: 'job-review-9' }, review: review() } });

    await userEvent.click(await screen.findByRole('button', { name: 'More' }));

    expect(screen.getByRole('menuitem', { name: 'Review' })).toBeInTheDocument();
  });
});

describe('rounds, and the notes grouped by weight', () => {
  const must = (overrides: Parameters<typeof reviewNote>[0] = {}) => reviewNote({ weight: 'must', ...overrides });
  const could = (overrides: Parameters<typeof reviewNote>[0] = {}) => reviewNote({ weight: 'could', ...overrides });
  const withNotes = (notes: ReturnType<typeof reviewNote>[], overrides: Parameters<typeof review>[0] = {}) => ({ review: review({ notes, ...overrides }) });

  it('says which round the review is', async () => {
    await openReview({ review: withNotes([must()], { round: 2 }) });

    expect(await panel().findByText('Round 2')).toBeInTheDocument();
  });

  it('groups the open notes: those to settle before publishing first, then the optional ones, each with its count', async () => {
    await openReview({
      review: withNotes([must({ id: 'a', body: 'Lead with the failure.' }), could({ id: 'b', body: 'Tighten the close.' }), must({ id: 'c', body: 'Say who this is for.' }), could({ id: 'd', body: 'Vary the verbs.' })]),
    });

    const settle = within(await panel().findByRole('region', { name: 'To settle before publishing (2)' }));
    const optional = within(panel().getByRole('region', { name: 'Optional (2)' }));
    expect(settle.getAllByRole('listitem').map((item) => item.querySelector('.review-note__body')?.textContent)).toEqual(['Lead with the failure.', 'Say who this is for.']);
    expect(optional.getAllByRole('listitem').map((item) => item.querySelector('.review-note__body')?.textContent)).toEqual(['Tighten the close.', 'Vary the verbs.']);
    expect(panel().getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent)).toEqual(['To settle before publishing (2)', 'Optional (2)']);
  });

  it('shows no kind of badge besides the group: a note is not marked must or could', async () => {
    await openReview({ review: withNotes([must(), could({ id: 'b' })]) });

    await panel().findByRole('region', { name: 'Optional (1)' });
    expect(panel().queryByText(/^must$|^could$/i)).not.toBeInTheDocument();
  });

  it('leaves out a group that has no open note', async () => {
    await openReview({ review: withNotes([must()]) });

    await panel().findByRole('region', { name: 'To settle before publishing (1)' });
    expect(panel().queryByRole('region', { name: /^Optional/ })).not.toBeInTheDocument();
  });

  it('says that a ready article can be published and that the notes below are optional', async () => {
    await openReview({ review: withNotes([could()], { verdict: 'ready' }) });

    expect(await panel().findByText('Ready to publish.')).toBeInTheDocument();
    expect(panel().getByText('The notes below are optional.')).toBeInTheDocument();
    expect(panel().getByRole('region', { name: 'Optional (1)' })).toBeInTheDocument();
  });

  it('does not say the notes are optional when the verdict asks for something to be settled, or when none is open', async () => {
    await openReview({ review: withNotes([must(), could({ id: 'b' })]) });
    expect(await panel().findByText('Nearly ready: a few things to settle first.')).toBeInTheDocument();
    expect(panel().queryByText('The notes below are optional.')).not.toBeInTheDocument();
  });

  it('counts only the open notes to settle in the tab', async () => {
    await openReview({ review: withNotes([must({ id: 'a' }), must({ id: 'b' }), could({ id: 'c' }), must({ id: 'd', status: 'discarded' })]) });

    expect(await screen.findByRole('tab', { name: 'Review · 2' })).toBeInTheDocument();
  });

  it('shows no number in the tab while only optional notes are open', async () => {
    await openReview({ review: withNotes([could({ id: 'a' }), could({ id: 'b' })], { verdict: 'ready' }) });
    expect(await screen.findByRole('tab', { name: 'Review' })).toBeInTheDocument();
  });

  it('shows Review · 0 when every note has been decided', async () => {
    await openReview({ review: withNotes([could({ status: 'accepted', comment_id: 'm-1' })], { verdict: 'ready' }) });

    expect(await screen.findByRole('tab', { name: 'Review · 0' })).toBeInTheDocument();
  });

  it('keeps Accept all for every open note, the optional ones too', async () => {
    const { backend } = await openReview({ review: withNotes([must({ id: 'a' }), could({ id: 'b' })]) });

    await userEvent.click(await panel().findByRole('button', { name: 'Accept all (2)' }));

    await waitFor(() => expect(decisions(backend)).toHaveLength(2));
  });

  it('shows a review made before notes were weighed as one group of notes to settle, as it was', async () => {
    await openReview({ review: withNotes([could({ id: 'a' }), could({ id: 'b' })], { verdict: 'nearly_ready' }) });

    expect(await panel().findByRole('region', { name: 'Notes to settle (2)' })).toBeInTheDocument();
    expect(panel().queryByRole('region', { name: /^Optional/ })).not.toBeInTheDocument();
    expect(await screen.findByRole('tab', { name: 'Review · 2' })).toBeInTheDocument();
  });
});
