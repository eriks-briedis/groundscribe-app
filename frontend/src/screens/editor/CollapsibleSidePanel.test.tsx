import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { comment as commentMark, doc, paragraph, placeCaret, rangeOf, stubLayout, text, claim as claimMark } from '@/editor/testing';
import { claim, claimList, detail, evidence } from '@/test/claims';
import { comment, commentList } from '@/test/comments';
import { openWithComments } from '@/test/commentsScreen';
import { OPENED, liveEditor } from '@/test/editorScreen';
import { review } from '@/test/review';
import { stubMarginLayout } from '@/test/margin';
import { stubWindowWidth } from '@/test/windowWidth';

import { RAIL_COLLAPSED_KEY, SIDE_PANEL_COLLAPSED_KEY } from './useRailCollapsed';

beforeEach(() => {
  localStorage.clear();
  stubLayout();
  stubMarginLayout({ area: 700, tops: {} });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const PASSED = claim({ id: 'c-1', text: '6 of 10 tests passed', state: 'evidence_linked', evidence: [evidence()] });
const ARTICLE: OpenedDocument = {
  ...OPENED,
  document: doc(
    paragraph(
      'intro',
      text('We moved the suite.', commentMark('m-1')),
      text(' '),
      text('6 of 10 tests passed', claimMark('c-1')),
      text('.'),
    ),
  ) as unknown as StoredDocument,
};

async function open(comments = [comment({ id: 'm-1', body: 'Say what went wrong.' })]) {
  await openWithComments({
    article: ARTICLE,
    list: commentList(comments),
    extra: { '/projects/p-1/articles/a-1/claims': claimList([PASSED]), '/projects/p-1/articles/a-1/claims/c-1': detail(PASSED) },
  });
}

const panel = () => screen.getByRole('region', { name: 'Review' });
const fold = () => screen.getByRole('button', { name: 'Collapse evidence and comments' });
const unfold = () => screen.getByRole('button', { name: 'Expand evidence and comments' });
const evidencePanel = () => screen.queryByRole('complementary', { name: 'Evidence' });
const inArticle = (words: string) => within(screen.getByRole('textbox', { name: 'Article' })).getByText(words);
/** The caret in the article, which takes the keyboard a moment after it is asked to. */
async function caretAt(position: number) {
  act(() => {
    liveEditor().commands.focus();
    placeCaret(liveEditor(), position);
  });
  await waitFor(() => expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus());
}
const markedText = (id: string) => screen.getByRole('textbox', { name: 'Article' }).querySelector(`[data-comment-id="${id}"]`) as HTMLElement;

describe('folding the side panel in the editor', () => {
  it('folds into a thin strip and opens again, and the keyboard stays on the button', async () => {
    await open();
    expect(within(panel()).getByRole('tablist', { name: 'Side panel' })).toBeInTheDocument();

    await userEvent.click(fold());

    expect(panel()).toHaveClass('side-panel--folded');
    expect(within(panel()).queryByRole('tablist')).not.toBeInTheDocument();
    expect(unfold()).toHaveFocus();
    expect(screen.getByRole('textbox', { name: 'Article' })).toBeInTheDocument();

    await userEvent.click(unfold());
    expect(panel()).not.toHaveClass('side-panel--folded');
    expect(within(panel()).getByRole('tablist', { name: 'Side panel' })).toBeInTheDocument();
    expect(fold()).toHaveFocus();
  });

  it('is reached with the keyboard and says whether it is open', async () => {
    await open();

    fold().focus();
    expect(fold()).toHaveAttribute('aria-expanded', 'true');
    await userEvent.keyboard('{Enter}');

    expect(unfold()).toHaveAttribute('aria-expanded', 'false');
  });

  it('is remembered for the browser, apart from the left panel', async () => {
    await open();
    await userEvent.click(fold());
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('true');
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBeNull();
    cleanup();

    await open();

    expect(unfold()).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Collapse claims and sources' })).toBeInTheDocument();
  });

  it('folds the left panel without folding this one', async () => {
    await open();

    await userEvent.click(screen.getByRole('button', { name: 'Collapse claims and sources' }));

    expect(fold()).toBeInTheDocument();
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBeNull();
  });
});

describe('the folded side panel', () => {
  it('has a button for the review, that says how many notes wait', async () => {
    await openWithComments({ article: ARTICLE, review: { review: review() } });
    await screen.findByRole('tab', { name: 'Review · 3' });

    await userEvent.click(fold());

    const button = within(panel()).getByRole('button', { name: 'Review, 3' });
    expect(button.parentElement).toHaveTextContent('3');
    await userEvent.click(button);
    expect(screen.getByRole('tab', { name: /^Review/, selected: true })).toHaveFocus();
  });

  it('is opened on the review when a review is started', async () => {
    await open();
    await userEvent.click(fold());

    await userEvent.click(screen.getByRole('button', { name: 'Review article' }));
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Review the article' })).getByRole('button', { name: 'Start review' }));

    expect(await screen.findByRole('tab', { name: /^Review/, selected: true })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Expand evidence and comments' })).not.toBeInTheDocument();
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('false');
  });

  it('has a button for the evidence, and one for the comments that says how many there are', async () => {
    await open([comment({ id: 'm-1' }), comment({ id: 'm-2', body: 'Cut it.' })]);
    await screen.findByRole('tab', { name: 'Comments · 2' });

    await userEvent.click(fold());

    expect(within(panel()).getByRole('button', { name: 'Evidence' })).toBeInTheDocument();
    const comments = within(panel()).getByRole('button', { name: 'Comments, 2' });
    expect(comments).toHaveAttribute('title', 'Comments, 2');
    expect(comments.parentElement).toHaveTextContent('2');
  });

  it('shows no number where there are no comments', async () => {
    await open([]);
    await screen.findByRole('tab', { name: 'Comments · 0' });

    await userEvent.click(fold());

    expect(within(panel()).getByRole('button', { name: 'Comments' }).parentElement).toHaveTextContent('');
  });

  it('opens on the comments with the Comments button, and the keyboard is on the selected tab', async () => {
    await open();
    await userEvent.click(fold());

    await userEvent.click(within(panel()).getByRole('button', { name: 'Comments, 1' }));

    const tab = screen.getByRole('tab', { name: /^Comments/, selected: true });
    expect(tab).toHaveFocus();
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('false');
  });

  it('opens on the evidence with the Evidence button, from the keyboard, with the keyboard on its tab', async () => {
    await open();
    await userEvent.click(screen.getByRole('tab', { name: /^Comments/ }));
    await userEvent.click(fold());
    within(panel()).getByRole('button', { name: 'Evidence' }).focus();

    await userEvent.keyboard('{Enter}');

    const tab = screen.getByRole('tab', { name: 'Evidence', selected: true });
    expect(tab).toHaveFocus();
  });

  it('is not opened by a claim that is chosen in the article, which shows its evidence once the panel is opened', async () => {
    await open();
    await userEvent.click(fold());

    await userEvent.click(inArticle('6 of 10 tests passed'));

    expect(inArticle('6 of 10 tests passed')).toHaveClass('claim--selected');
    expect(unfold()).toBeInTheDocument();
    expect(evidencePanel()).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();

    await userEvent.click(unfold());
    expect(await screen.findByRole('complementary', { name: 'Evidence' })).toBeInTheDocument();
  });

  it('is not opened by a click on a comment in the article either', async () => {
    await open();
    await userEvent.click(fold());

    fireEvent.click(markedText('m-1'));

    expect(unfold()).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Comments' })).not.toBeInTheDocument();
  });

  it('is opened by a state chosen in the left panel, on the evidence of its next claim', async () => {
    await open();
    await userEvent.click(fold());

    await userEvent.click(await screen.findByRole('button', { name: /^Evidence-linked/ }));

    expect(await screen.findByRole('complementary', { name: 'Evidence' })).toBeInTheDocument();
    expect(fold()).toBeInTheDocument();
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('false');
  });

  it('is opened by Alt+Enter on a claim, and the keyboard goes to its evidence', async () => {
    await open();
    await userEvent.click(fold());
    await caretAt(rangeOf(liveEditor(), '6 of 10').from + 2);

    await userEvent.keyboard('{Alt>}{Enter}{/Alt}');

    const evidenceFor = await screen.findByRole('complementary', { name: 'Evidence' });
    await waitFor(() => expect(evidenceFor).toHaveFocus());
  });

  it('is opened by Alt+Enter on a comment that has no margin, on its card in the Comments tab', async () => {
    await open();
    await userEvent.click(fold());
    await caretAt(3);

    await userEvent.keyboard('{Alt>}{Enter}{/Alt}');

    expect(await screen.findByRole('tab', { name: /^Comments/, selected: true })).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByRole('region', { name: 'Comments' })).getByRole('button', { name: /Say what went wrong\./ })).toHaveFocus());
  });

  it('is left folded by Alt+Enter on a comment whose card stands beside the text', async () => {
    stubWindowWidth(1680);
    stubMarginLayout({ area: 1100, tops: { 'm-1': 40 } });
    await open();
    await userEvent.click(fold());
    await caretAt(3);

    await userEvent.keyboard('{Alt>}{Enter}{/Alt}');

    const card = within(screen.getByRole('region', { name: 'Comments beside the text' })).getByRole('button', { name: /Say what went wrong\./ });
    await waitFor(() => expect(card).toHaveFocus());
    expect(unfold()).toBeInTheDocument();
  });
});

describe('the side panel where it is not a column', () => {
  it('is not offered on a window that has the comments in a dialog, and the stored choice is not touched', async () => {
    localStorage.setItem(SIDE_PANEL_COLLAPSED_KEY, 'true');
    stubWindowWidth(1000);
    await open();

    expect(screen.queryByRole('region', { name: 'Review' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /evidence and comments/ })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Comments · 1' }));
    expect(await screen.findByRole('dialog', { name: 'Comments' })).toBeInTheDocument();
    await userEvent.click(inArticle('6 of 10 tests passed'));
    expect(await screen.findByRole('dialog', { name: 'Evidence' })).toBeInTheDocument();
    expect(localStorage.getItem(SIDE_PANEL_COLLAPSED_KEY)).toBe('true');
  });

  it('is not offered on a phone', async () => {
    stubWindowWidth(390);
    await open();

    expect(screen.queryByRole('button', { name: /evidence and comments/ })).not.toBeInTheDocument();
  });
});
