import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { annotatedText, select, stubLayout } from '@/editor/testing';
import { comment, commentList, } from '@/test/comments';
import { commentedArticle, openWithComments } from '@/test/commentsScreen';
import { liveEditor } from '@/test/editorScreen';
import { refusal } from '@/test/backend';
import { stubWindowWidth } from '@/test/windowWidth';

beforeEach(() => {
  stubLayout();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
  const real = globalThis.crypto;
  vi.stubGlobal('crypto', { getRandomValues: (array: Uint8Array) => real.getRandomValues(array), randomUUID: () => '00000000-0000-4000-8000-000000000001' });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const COMMENT = '/projects/p-1/comments/00000000-0000-4000-8000-000000000001';
const saved = () => new Response(JSON.stringify(comment({ id: '00000000-0000-4000-8000-000000000001' })), { status: 201 });
const floating = () => document.querySelector<HTMLElement>('.selection-comment__button');

/** What a person does: the article has the focus and text is selected in it. */
function selectText(needle = 'old index') {
  act(() => {
    liveEditor().view.dom.focus();
    select(liveEditor(), needle);
  });
}

describe('commenting from the button beside the selection, on a wide window', () => {
  it('has a button when text is selected, which opens a box at the selection with the text area focused and the text still highlighted', async () => {
    await openWithComments({ article: commentedArticle({}) });
    expect(floating()).toBeNull();

    selectText();
    await userEvent.click(floating() as HTMLElement);

    const form = screen.getByRole('form', { name: 'New comment' });
    expect(form.closest('.selection-comment__box')).not.toBeNull();
    expect(within(form).getByRole('textbox', { name: 'New comment on the selection' })).toHaveFocus();
    expect(within(form).getByRole('button', { name: 'Add comment' })).toBeInTheDocument();
    expect(within(form).getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' }).querySelector('.selection-mark')).toHaveTextContent('old index');
    // Not in the panel as well.
    expect(screen.getAllByRole('form', { name: 'New comment' })).toHaveLength(1);
  });

  it('opens the same box from the toolbar and from the shortcut', async () => {
    await openWithComments({ article: commentedArticle({}) });
    selectText();

    await userEvent.click(within(screen.getByRole('toolbar', { name: 'Formatting' })).getByRole('button', { name: 'Comment on selection' }));
    expect(screen.getByRole('form', { name: 'New comment' }).closest('.selection-comment__box')).not.toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    selectText();
    await userEvent.keyboard('{Control>}{Alt>}m{/Alt}{/Control}');
    expect(await screen.findByRole('form', { name: 'New comment' })).toBeInTheDocument();
  });

  it('adds the comment with Ctrl and Enter and the writer goes on after the text', async () => {
    const { backend } = await openWithComments({ article: commentedArticle({}), extra: { [COMMENT]: saved } });
    selectText();
    await userEvent.click(floating() as HTMLElement);

    await userEvent.type(screen.getByRole('textbox', { name: 'New comment on the selection' }), 'Shorter.{Control>}{Enter}{/Control}');

    await waitFor(() => expect(annotatedText(liveEditor())).toContain('old index{00000000-0000-4000-8000-000000000001}'));
    expect(backend.commands.find((command) => command.path === COMMENT)?.body).toEqual({ body: 'Shorter.', quote: 'old index', scope: 'selection' });
    await waitFor(() => expect(screen.queryByRole('form', { name: 'New comment' })).not.toBeInTheDocument());
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
  });

  it('gives it up with Escape, and the focus and the selection are back in the article', async () => {
    await openWithComments({ article: commentedArticle({}) });
    selectText();
    await userEvent.click(floating() as HTMLElement);

    await userEvent.type(screen.getByRole('textbox', { name: 'New comment on the selection' }), 'Never mind.{Escape}');

    expect(screen.queryByRole('form', { name: 'New comment' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toHaveFocus();
    expect(liveEditor().state.doc.textBetween(liveEditor().state.selection.from, liveEditor().state.selection.to)).toBe('old index');
  });

  it('takes the mark out again and says why when the comment could not be saved, and keeps what was written', async () => {
    await openWithComments({ article: commentedArticle({}), extra: { [COMMENT]: () => refusal(409, 'A project can have 200 comments.') } });
    selectText();
    await userEvent.click(floating() as HTMLElement);

    await userEvent.type(screen.getByRole('textbox', { name: 'New comment on the selection' }), 'Shorter.{Control>}{Enter}{/Control}');

    expect(await screen.findByText('A project can have 200 comments.')).toBeInTheDocument();
    expect(annotatedText(liveEditor()).join('')).not.toContain('{0000');
    expect(screen.getByRole('textbox', { name: 'New comment on the selection' })).toHaveValue('Shorter.');
  });

  it('is not offered for a caret', async () => {
    await openWithComments({ article: commentedArticle({}) });
    act(() => {
      liveEditor().view.dom.focus();
      liveEditor().commands.setTextSelection(3);
    });

    expect(floating()).toBeNull();
  });
});

describe('commenting from the button on a narrower window', () => {
  it('floats above the selection and opens the Comments sheet to write in, as the toolbar does', async () => {
    stubWindowWidth(1100);
    await openWithComments({ article: commentedArticle({}), list: commentList() });
    selectText();

    expect(floating()?.closest('.selection-comment')).toHaveClass('selection-comment--above');
    await userEvent.click(floating() as HTMLElement);

    const sheet = await screen.findByRole('dialog', { name: 'Comments' });
    expect(within(sheet).getByRole('form', { name: 'New comment' })).toBeInTheDocument();
    expect(document.querySelector('.selection-comment__box')).toBeNull();
  });

  it('is at the edge of the page on a phone, where the phone\'s own selection menu is', async () => {
    stubWindowWidth(390);
    await openWithComments({ article: commentedArticle({}) });
    selectText();

    expect(floating()?.closest('.selection-comment')).toHaveClass('selection-comment--edge');
  });
});
