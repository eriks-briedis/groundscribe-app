import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { placeCaret, rangeOf, stubLayout } from '@/editor/testing';
import { comment, commentList, proposal } from '@/test/comments';
import { commentedArticle, openWithComments } from '@/test/commentsScreen';
import { liveEditor } from '@/test/editorScreen';
import { stubMarginLayout } from '@/test/margin';
import { stubWindowWidth } from '@/test/windowWidth';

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

const margin = () => within(screen.getByRole('region', { name: 'Comments beside the text' }));
const panel = () => within(screen.getByRole('region', { name: 'Comments' }));
const cards = () => margin().getAllByRole('listitem');
const top = (card: HTMLElement) => Number.parseInt(card.style.top, 10);

const TWO = () =>
  commentList([
    comment({ id: 'm-1', body: 'Lead with what went wrong.' }),
    comment({ id: 'm-2', body: 'Cut this in half.', quote: 'The old index passed 8 of 10.' }),
  ]);

async function openMargin(tops: Record<string, number>, { list = TWO(), width = 1680, area = 1100 }: { list?: ReturnType<typeof TWO>; width?: number; area?: number } = {}) {
  stubWindowWidth(width);
  stubMarginLayout({ area, tops });
  const opened = await openWithComments({ article: commentedArticle({ first: true, second: true }), list });
  await screen.findAllByRole('listitem');
  return opened;
}

describe('the comments beside the article', () => {
  it('are a labelled region of cards, in the order of the text, each level with the start of its text', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 });

    await waitFor(() => expect(cards().map(top)).toEqual([40, 300]));
    expect(cards()[0]).toHaveTextContent('1Lead with what went wrong.Pending');
    expect(cards()[1]).toHaveTextContent('2Cut this in half.Pending');
  });

  it('follow their text when it moves', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 });
    await waitFor(() => expect(cards().map(top)).toEqual([40, 300]));

    vi.mocked(Element.prototype.getBoundingClientRect).mockImplementation(function (this: Element) {
      const id = this.getAttribute('data-comment-id');
      return new DOMRect(0, id === null ? 0 : id === 'm-2' ? 480 : 40, 0, 0);
    });
    act(() => liveEditor().commands.insertContentAt(1, 'A new line of text. '));

    await waitFor(() => expect(cards().map(top)).toEqual([40, 480]));
  });

  it('never overlap: a later card is pushed down below the one before it', async () => {
    await openMargin({ 'm-1': 100, 'm-2': 110 });

    await waitFor(() => expect(top(cards()[1] as HTMLElement)).toBe(100 + 60 + 8));
    expect(top(cards()[0] as HTMLElement)).toBe(100);
  });

  it('give the selected card its exact place, and the others move round it', async () => {
    await openMargin({ 'm-1': 100, 'm-2': 110 });
    await waitFor(() => expect(top(cards()[1] as HTMLElement)).toBe(168));

    await userEvent.click(within(cards()[1] as HTMLElement).getByRole('button', { name: /Cut this in half/ }));

    await waitFor(() => expect(top(cards()[1] as HTMLElement)).toBe(110));
    expect(top(cards()[0] as HTMLElement)).toBe(110 - 8 - 60);
  });

  it('leave out a comment whose text is not in the article', async () => {
    await openMargin({ 'm-1': 40 }, { list: commentList([comment({ id: 'm-1' }), comment({ id: 'm-9', body: 'Not marked anywhere.' })]) });

    await waitFor(() => expect(cards()).toHaveLength(1));
    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    expect(panel().getAllByRole('listitem').filter((item) => item.classList.contains('comment-card'))).toHaveLength(2);
  });

  it('are not shown where the window is not wide, whatever room the area has', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 }, { width: 1100 });

    expect(screen.queryByRole('region', { name: 'Comments beside the text' })).not.toBeInTheDocument();
  });

  it('are not shown where the area has no room for them beside the sheet', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 }, { area: 700 });

    expect(screen.queryByRole('region', { name: 'Comments beside the text' })).not.toBeInTheDocument();
  });

  it('show only two lines and the state of a card that is not selected, and everything of the one that is', async () => {
    const answered = commentList([comment({ id: 'm-1', status: 'proposed' }), comment({ id: 'm-2', body: 'Cut this in half.', quote: 'The old index passed 8 of 10.' })], [proposal({ note: 'Led with the failure.' })]);
    await openMargin({ 'm-1': 40, 'm-2': 300 }, { list: answered });

    expect(within(cards()[0] as HTMLElement).getByText('Proposed')).toBeInTheDocument();
    expect(within(cards()[0] as HTMLElement).queryByText('Led with the failure.')).not.toBeInTheDocument();
    expect(within(cards()[1] as HTMLElement).queryByRole('button', { name: 'Fix this' })).not.toBeInTheDocument();

    await userEvent.click(within(cards()[0] as HTMLElement).getByRole('button', { name: /Lead with what went wrong/ }));

    const selected = cards()[0] as HTMLElement;
    expect(within(selected).getByText('Led with the failure.')).toBeInTheDocument();
    for (const name of ['Accept', 'Reject', 'Retry']) expect(within(selected).getByRole('button', { name })).toBeInTheDocument();
  });

  it('do what the panel does: fix a comment from its card', async () => {
    const { backend } = await openMargin({ 'm-1': 40, 'm-2': 300 });

    await userEvent.click(within(cards()[1] as HTMLElement).getByRole('button', { name: /Cut this in half/ }));
    await userEvent.click(within(cards()[1] as HTMLElement).getByRole('button', { name: 'Fix this' }));

    await waitFor(() => expect(backend.commands.find((command) => command.path === '/projects/p-1/articles/a-1/comments/fix')?.body).toEqual({ comment_ids: ['m-2'] }));
  });
});

describe('the margin, the panel and the article agree on which comment is selected', () => {
  const selectedCards = () => screen.getAllByRole('listitem').filter((item) => item.getAttribute('aria-current') === 'true');

  it('a card chosen in the margin is chosen in the panel, and its text is highlighted', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 });

    await userEvent.click(within(cards()[1] as HTMLElement).getByRole('button', { name: /Cut this in half/ }));

    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    expect(selectedCards()).toHaveLength(2);
    expect(selectedCards().every((card) => card.textContent?.includes('Cut this in half.'))).toBe(true);
    expect(screen.getByRole('textbox', { name: 'Article' }).querySelector('.comment-mark--selected')).toHaveTextContent('The old index passed 8 of 10.');
  });

  it('a card chosen in the panel is chosen in the margin', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 });
    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));

    await userEvent.click(within(panel().getAllByRole('listitem')[0] as HTMLElement).getByRole('button', { name: /Lead with what went wrong/ }));

    expect(cards()[0]).toHaveAttribute('aria-current', 'true');
    expect(cards()[1]).not.toHaveAttribute('aria-current');
  });

  it('a click on the marked text chooses its card in the margin and leaves the panel on the tab it was on', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 });
    expect(screen.getByRole('tab', { name: 'Evidence', selected: true })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('textbox', { name: 'Article' }).querySelector('[data-comment-id="m-2"]') as HTMLElement);

    await waitFor(() => expect(cards()[1]).toHaveAttribute('aria-current', 'true'));
    expect(screen.getByRole('tab', { name: 'Evidence', selected: true })).toBeInTheDocument();
  });

  it('Alt and Enter on the marked text chooses its card and the keyboard goes to it', async () => {
    await openMargin({ 'm-1': 40, 'm-2': 300 });
    const { from } = rangeOf(liveEditor(), 'The old index passed 8 of 10.');
    act(() => {
      liveEditor().commands.focus();
      placeCaret(liveEditor(), from + 2);
    });

    await userEvent.keyboard('{Alt>}{Enter}{/Alt}');

    await waitFor(() => expect(within(cards()[1] as HTMLElement).getByRole('button', { name: /Cut this in half/ })).toHaveFocus());
    expect(cards()[1]).toHaveAttribute('aria-current', 'true');
  });
});

describe('where there is no margin', () => {
  it('a click on the marked text brings up the panel, as it did', async () => {
    stubWindowWidth(1440);
    stubMarginLayout({ area: 700, tops: {} });
    await openWithComments({ article: commentedArticle({ first: true, second: true }), list: TWO() });
    await screen.findAllByRole('listitem');

    fireEvent.click(screen.getByRole('textbox', { name: 'Article' }).querySelector('[data-comment-id="m-2"]') as HTMLElement);

    expect(await screen.findByRole('tab', { name: /^Comments/, selected: true })).toBeInTheDocument();
  });
});
