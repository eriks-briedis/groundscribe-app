import type { Editor as TiptapEditor } from '@tiptap/core';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createRef } from 'react';
import { beforeAll, describe, expect, it, vi } from 'vitest';

import { Editor, type EditorHandle, type EditorProps } from './Editor';
import { EditorErrorBoundary } from './EditorErrorBoundary';
import { PLACEHOLDER } from './extensions';
import { bold, claim, comment, doc, paragraph, placeCaret, rangeOf, select, stubLayout, text, type } from './testing';
import type { DocumentJSON } from './types';

beforeAll(stubLayout);

const article = () =>
  doc(
    { type: 'heading', attrs: { id: 'title', level: 1 }, content: [text('Notes')] },
    paragraph('intro', text('We moved. ', comment('m1')), text('6 of 10 tests passed', claim('c1'), comment('m1')), text('. Fine.', comment('m1'))),
    paragraph('next', text('The old index passed 8 of 10', claim('c2')), text('. Latency stayed low', claim('c3')), text('.')),
  );

function renderEditor(props: Partial<EditorProps> = {}) {
  const ref = createRef<EditorHandle>();
  const view = render(<Editor ref={ref} ariaLabel="Article" initialDocument={article()} {...props} />);
  const content = screen.getByRole('textbox', { name: 'Article' });
  const handle = () => {
    if (!ref.current) throw new Error('The editor has no handle yet');
    return ref.current;
  };
  // The live editor behind the DOM, for making selections and typing as a user would.
  const live = (content as HTMLElement & { editor: TiptapEditor }).editor;
  return { ...view, content, handle, live };
}

const toolbar = () => screen.getByRole('toolbar', { name: 'Formatting' });
const button = (name: string | RegExp) => within(toolbar()).getByRole('button', { name });

describe('<Editor>', () => {
  it('shows the document as a labelled multi-line text box', () => {
    const { content } = renderEditor();
    expect(content).toHaveAttribute('aria-multiline', 'true');
    expect(content).toHaveAttribute('contenteditable', 'true');
    expect(content).toHaveTextContent('6 of 10 tests passed');
    expect(content).toHaveClass('prose');
  });

  it('shows a placeholder in an empty document', () => {
    const { content } = renderEditor({ initialDocument: undefined });
    expect(content.querySelector('[data-placeholder]')).toHaveAttribute('data-placeholder', PLACEHOLDER);
  });

  it('refuses to load a document that does not fit the schema', () => {
    const invalid = doc({ type: 'table' });
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    expect(() => render(<Editor ariaLabel="Article" initialDocument={invalid} />)).toThrow();
  });

  it('inside its error boundary, says a document could not be opened and offers its JSON, instead of taking the page down', async () => {
    const invalid = doc({ type: 'table' });
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    render(
      <div>
        <p>The rest of the page</p>
        <EditorErrorBoundary document={invalid}>
          <Editor ariaLabel="Article" initialDocument={invalid} />
        </EditorErrorBoundary>
      </div>,
    );

    expect(screen.getByText('The rest of the page')).toBeInTheDocument();
    const problem = screen.getByRole('alert');
    expect(problem).toHaveTextContent('This document could not be opened');
    expect(problem).toHaveTextContent(/table/);
    expect(screen.getByLabelText('The document as stored (JSON)')).toHaveValue(JSON.stringify(invalid, null, 2));

    await userEvent.click(screen.getByRole('button', { name: 'Copy JSON' }));
    expect(writeText).toHaveBeenCalledWith(JSON.stringify(invalid, null, 2));
    expect(screen.getByRole('status')).toHaveTextContent('Copied.');
    vi.unstubAllGlobals();
  });

  it('selects the JSON when the clipboard cannot be written', async () => {
    const invalid = doc({ type: 'table' });
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: () => Promise.reject(new Error('denied')) } });
    render(
      <EditorErrorBoundary document={invalid}>
        <Editor ariaLabel="Article" initialDocument={invalid} />
      </EditorErrorBoundary>,
    );

    await userEvent.click(screen.getByRole('button', { name: 'Copy JSON' }));
    expect(screen.getByRole('status')).toHaveTextContent('The JSON is selected');
    const shown = screen.getByLabelText<HTMLTextAreaElement>('The document as stored (JSON)');
    expect(shown.selectionEnd - shown.selectionStart).toBe(shown.value.length);
    vi.unstubAllGlobals();
  });

  it('drops a link with a forbidden address from the document it loads, and keeps the text', () => {
    const link = (href: string) => ({ type: 'link', attrs: { href } });
    const { content, handle } = renderEditor({
      initialDocument: doc(paragraph('p', text('bad', link('javascript:alert(1)')), text(' good', link('https://example.com/a')))),
    });
    expect([...content.querySelectorAll('a')].map((anchor) => anchor.getAttribute('href'))).toEqual(['https://example.com/a']);
    expect(content).toHaveTextContent('bad good');
    expect(JSON.stringify(handle().getDocument())).not.toContain('javascript');
  });

  it('reports every document change, and none on load or on a moved caret', () => {
    const onChange = vi.fn<(changed: DocumentJSON) => void>();
    const { live } = renderEditor({ onChange });
    act(() => placeCaret(live, rangeOf(live, 'We moved').from));
    expect(onChange).not.toHaveBeenCalled();
    act(() => type(live, 'Then '));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(onChange.mock.calls[0]?.[0])).toContain('"text":"Then "');
  });

  it('reports the selection with its anchor', () => {
    const onSelectionChange = vi.fn();
    const { live } = renderEditor({ onSelectionChange });
    act(() => select(live, 'old index'));
    expect(onSelectionChange).toHaveBeenLastCalledWith({
      anchor: { blockId: 'next', start: 4, end: 13, quote: 'old index' },
      text: 'old index',
      empty: false,
    });
  });

  it('reports when undo and redo become possible', () => {
    const onHistoryChange = vi.fn();
    const { live, handle } = renderEditor({ onHistoryChange });
    expect(handle().canUndo()).toBe(false);
    act(() => type(live, 'x'));
    expect(onHistoryChange).toHaveBeenLastCalledWith({ canUndo: true, canRedo: false, undoDepth: 1 });
    act(() => handle().undo());
    expect(onHistoryChange).toHaveBeenLastCalledWith({ canUndo: false, canRedo: true, undoDepth: 0 });
    expect(handle().canRedo()).toBe(true);
    act(() => handle().redo());
    expect(live.state.doc.textContent.startsWith('x')).toBe(true);
  });

  it('returns the document through its handle, with every block id', () => {
    const { handle } = renderEditor();
    expect(handle().getDocument()).toEqual(article());
  });

  it('is not editable and has no toolbar when read-only', () => {
    const { content } = renderEditor({ readOnly: true });
    expect(content).toHaveAttribute('contenteditable', 'false');
    expect(content).toHaveAttribute('aria-readonly', 'true');
    expect(screen.queryByRole('toolbar')).not.toBeInTheDocument();
  });
});

describe('annotations in the editor', () => {
  const presentation: Partial<EditorProps> = {
    claimStates: { c1: 'contradicted', c2: 'evidence' },
    selectedClaimId: 'c2',
    comments: [{ id: 'm1', number: 4, status: 'pending' }],
  };

  it('draws each claim in its state, with a labelled icon after it', () => {
    const { content } = renderEditor(presentation);
    const contradicted = within(content).getByText('6 of 10 tests passed');
    expect(contradicted).toHaveClass('claim', 'claim--contradicted');
    expect(within(content).getByRole('img', { name: 'Contradicted' })).toBeInTheDocument();
    expect(within(content).getByText('The old index passed 8 of 10')).toHaveClass('claim--evidence', 'claim--selected');
    expect(within(content).getByRole('img', { name: 'Evidence-linked' })).toBeInTheDocument();
  });

  it('draws a claim without a state as unchecked', () => {
    const { content } = renderEditor(presentation);
    expect(within(content).getByText('. Latency stayed low')).toHaveClass('claim--unchecked');
    expect(within(content).getByRole('img', { name: 'Unchecked' })).toBeInTheDocument();
  });

  it('highlights a comment and shows its number after it', () => {
    const { content } = renderEditor(presentation);
    expect(within(content).getByText('We moved.')).toHaveClass('comment-mark');
    expect(within(content).getByRole('img', { name: 'Comment 4' })).toHaveTextContent('4');
  });

  it('does not draw a comment it was not told about', () => {
    const { content } = renderEditor({ comments: [] });
    expect(content.querySelector('.comment-mark, .comment-badge')).toBeNull();
  });

  it('repaints when the states change, without changing the document', () => {
    const onChange = vi.fn();
    const { content, rerender } = renderEditor({ ...presentation, onChange });
    rerender(<Editor ariaLabel="Article" initialDocument={article()} onChange={onChange} claimStates={{ c1: 'resolved' }} comments={[]} />);
    expect(within(content).getByText('6 of 10 tests passed')).toHaveClass('claim--resolved');
    expect(within(content).getByRole('img', { name: 'Resolved' })).toBeInTheDocument();
    expect(onChange).not.toHaveBeenCalled();
  });

  it('keeps the state out of the saved document', () => {
    const { handle } = renderEditor(presentation);
    expect(JSON.stringify(handle().getDocument())).not.toMatch(/contradicted|evidence|pending/);
  });

  it('reports a clicked claim, its icon, a clicked comment and its badge', async () => {
    const onClaimClick = vi.fn();
    const onCommentClick = vi.fn();
    const { content } = renderEditor({ ...presentation, onClaimClick, onCommentClick });
    await userEvent.click(within(content).getByText('6 of 10 tests passed'));
    await userEvent.click(within(content).getByRole('img', { name: 'Evidence-linked' }));
    expect(onClaimClick.mock.calls).toEqual([['c1'], ['c2']]);
    await userEvent.click(within(content).getByText('We moved.'));
    await userEvent.click(within(content).getByRole('img', { name: 'Comment 4' }));
    expect(onCommentClick.mock.calls).toEqual([['m1'], ['m1']]);
  });

  it('lets the keyboard step through annotations with F8 and open the one at the caret with Alt+Enter', () => {
    const onClaimClick = vi.fn();
    const onCommentClick = vi.fn();
    const { content, live } = renderEditor({ ...presentation, onClaimClick, onCommentClick });
    act(() => placeCaret(live, 1));
    fireEvent.keyDown(content, { key: 'F8' });
    fireEvent.keyDown(content, { key: 'Enter', altKey: true });
    expect(onCommentClick).toHaveBeenCalledWith('m1');
    fireEvent.keyDown(content, { key: 'F8' });
    fireEvent.keyDown(content, { key: 'Enter', altKey: true });
    expect(onClaimClick).toHaveBeenCalledWith('c1');
    fireEvent.keyDown(content, { key: 'F8', shiftKey: true });
    expect(live.state.selection.from).toBe(rangeOf(live, 'We moved.').from);
  });
});

describe('<EditorToolbar>', () => {
  it('leads with undo and redo where the page has no room for them in its header', async () => {
    const { live } = renderEditor({ withHistory: true });
    expect(button('Undo')).toBeDisabled();
    expect(button('Redo')).toBeDisabled();

    act(() => type(live, 'More. '));
    expect(button('Undo')).toBeEnabled();
    await userEvent.click(button('Undo'));
    expect(live.getText()).not.toContain('More.');
    expect(button('Redo')).toBeEnabled();
    await userEvent.click(button('Redo'));
    expect(live.getText()).toContain('More.');
  });

  it('has no undo and redo unless asked', () => {
    renderEditor();

    expect(within(toolbar()).queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument();
  });

  it('names the comment button by its words, with an icon that stands for them on a phone', () => {
    renderEditor({ onRequestComment: vi.fn() });

    const comment = button('Comment on selection');
    expect(comment.querySelector('svg[data-icon="comment"]')).not.toBeNull();
    expect(comment.querySelector('.editor-toolbar__comment-label')).toHaveTextContent('Comment on selection');
  });

  it('is one tab stop and moves between its controls with the arrow keys', async () => {
    renderEditor({ onRequestComment: vi.fn() });
    const items = within(toolbar()).getAllByRole('button');
    expect(items.filter((item) => item.tabIndex === 0)).toHaveLength(1);

    act(() => button(/Block type/).focus());
    await userEvent.keyboard('{ArrowRight}');
    expect(button('Bold')).toHaveFocus();
    expect(button('Bold')).toHaveAttribute('tabindex', '0');
    expect(button(/Block type/)).toHaveAttribute('tabindex', '-1');
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    // The disabled comment button is skipped: the last control that can act is Code.
    expect(button('Code')).toHaveFocus();
    await userEvent.keyboard('{Home}');
    expect(button(/Block type/)).toHaveFocus();
  });

  it('shows which marks are on at the selection and toggles them', async () => {
    const { live } = renderEditor({ initialDocument: doc(paragraph('p', text('plain '), text('strong', bold))) });
    act(() => select(live, 'strong'));
    expect(button('Bold')).toHaveAttribute('aria-pressed', 'true');
    expect(button('Italic')).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(button('Italic'));
    expect(button('Italic')).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(button('Bold'));
    expect(button('Bold')).toHaveAttribute('aria-pressed', 'false');
    expect(live.getJSON().content?.[0]?.content?.[1]).toEqual({ type: 'text', text: 'strong', marks: [{ type: 'italic' }] });
  });

  it('applies bold and italic from the keyboard', () => {
    const { content, live } = renderEditor();
    act(() => select(live, 'old index'));
    fireEvent.keyDown(content, { key: 'b', ctrlKey: true });
    fireEvent.keyDown(content, { key: 'i', ctrlKey: true });
    expect(button('Bold')).toHaveAttribute('aria-pressed', 'true');
    expect(button('Italic')).toHaveAttribute('aria-pressed', 'true');
  });

  it('changes the block type from its menu', async () => {
    const { live } = renderEditor();
    act(() => placeCaret(live, rangeOf(live, 'We moved').from));
    await userEvent.click(button('Block type: Paragraph'));
    const menu = screen.getByRole('menu', { name: 'Block type' });
    expect(within(menu).getByRole('menuitemradio', { name: 'Paragraph' })).toHaveAttribute('aria-checked', 'true');
    await userEvent.click(within(menu).getByRole('menuitemradio', { name: 'Heading 2' }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(live.state.doc.child(1).type.name).toBe('heading');
    expect(live.state.doc.child(1).attrs).toMatchObject({ level: 2, id: 'intro' });
    expect(button('Block type: Heading 2')).toBeInTheDocument();
  });

  it('opens the block type menu from the keyboard and closes it with Escape', async () => {
    renderEditor();
    act(() => button(/Block type/).focus());
    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitemradio', { name: 'Heading 1' })).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitemradio', { name: 'Heading 2' })).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(button(/Block type/)).toHaveFocus();
  });

  it('makes lists and quotations', async () => {
    const { live } = renderEditor();
    act(() => placeCaret(live, rangeOf(live, 'We moved').from));
    await userEvent.click(button('List'));
    expect(live.state.doc.child(1).type.name).toBe('bulletList');
    expect(button('List')).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(button('1. List (numbered)'));
    expect(live.state.doc.child(1).type.name).toBe('orderedList');
    await userEvent.click(button('1. List (numbered)'));
    await userEvent.click(button('Quote'));
    expect(live.state.doc.child(1).type.name).toBe('blockquote');
  });

  it('makes inline code from a selection inside a paragraph and a code block otherwise', async () => {
    const { live } = renderEditor();
    act(() => select(live, 'old index'));
    await userEvent.click(button('Code'));
    expect(live.state.doc.child(2).type.name).toBe('paragraph');
    expect(live.isActive('code')).toBe(true);

    act(() => placeCaret(live, rangeOf(live, 'We moved').from));
    await userEvent.click(button('Code'));
    expect(live.state.doc.child(1).type.name).toBe('codeBlock');
    expect(button('Code')).toHaveAttribute('aria-pressed', 'true');
  });

  it('adds a link to the selection through the popover', async () => {
    const { live } = renderEditor();
    act(() => select(live, 'old index'));
    await userEvent.click(button('Link'));
    const address = within(screen.getByRole('dialog', { name: 'Link' })).getByLabelText('Link address');
    expect(address).toHaveFocus();
    await userEvent.type(address, 'example.com/results{Enter}');

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const anchor = screen.getByText('old index').closest('a');
    expect(anchor).toHaveAttribute('href', 'https://example.com/results');
    expect(anchor).toHaveAttribute('rel', 'noopener noreferrer nofollow');
    expect(button('Link')).toHaveAttribute('aria-pressed', 'true');
  });

  it('refuses an address that is not a web or mail link', async () => {
    const { live } = renderEditor();
    act(() => select(live, 'old index'));
    await userEvent.click(button('Link'));
    await userEvent.type(screen.getByLabelText('Link address'), 'javascript:alert(1){Enter}');
    expect(screen.getByText(/Enter a web address/)).toBeInTheDocument();
    expect(JSON.stringify(live.getJSON())).not.toContain('javascript');
  });

  it('edits and removes an existing link', async () => {
    const linked = doc(paragraph('p', text('see '), text('the notes', { type: 'link', attrs: { href: 'https://example.com/a' } })));
    const { content, live } = renderEditor({ initialDocument: linked });
    act(() => placeCaret(live, rangeOf(live, 'notes').from));
    await userEvent.click(button('Link'));
    const address = screen.getByLabelText('Link address');
    expect(address).toHaveValue('https://example.com/a');
    await userEvent.clear(address);
    await userEvent.type(address, 'https://example.com/b{Enter}');
    expect(screen.getByText('the notes').closest('a')).toHaveAttribute('href', 'https://example.com/b');

    await userEvent.click(button('Link'));
    await userEvent.click(screen.getByRole('button', { name: 'Remove link' }));
    expect(content.querySelector('a')).toBeNull();
    expect(content).toHaveTextContent('see the notes');
  });

  it('opens a link in a new tab on Ctrl- or Cmd-click, cut off from this one', () => {
    const linked = doc(paragraph('p', text('see '), text('the notes', { type: 'link', attrs: { href: 'https://example.com/a' } })));
    renderEditor({ initialDocument: linked });
    const open = vi.spyOn(window, 'open').mockImplementation(() => null);
    const anchor = screen.getByText('the notes');

    expect(fireEvent.click(anchor, { ctrlKey: true })).toBe(false);
    fireEvent.click(anchor, { metaKey: true });
    expect(open).toHaveBeenCalledTimes(2);
    expect(open).toHaveBeenLastCalledWith('https://example.com/a', '_blank', 'noopener,noreferrer');
  });

  it('offers to open the link at the caret from the popover, in a new tab', async () => {
    const linked = doc(paragraph('p', text('see '), text('the notes', { type: 'link', attrs: { href: 'https://example.com/a' } })));
    const { live } = renderEditor({ initialDocument: linked });
    act(() => placeCaret(live, rangeOf(live, 'notes').from));
    await userEvent.click(button('Link'));

    const open = within(screen.getByRole('dialog', { name: 'Link' })).getByRole('link', { name: 'Open link' });
    expect(open).toHaveAttribute('href', 'https://example.com/a');
    expect(open).toHaveAttribute('target', '_blank');
    expect(open).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('opens the link popover with Mod+K and closes it with Escape', async () => {
    const { content, live } = renderEditor();
    act(() => select(live, 'old index'));
    fireEvent.keyDown(content, { key: 'k', ctrlKey: true });
    expect(await screen.findByRole('dialog', { name: 'Link' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('offers "Comment on selection" only while text is selected', async () => {
    const onRequestComment = vi.fn();
    const { live } = renderEditor({ onRequestComment });
    expect(button('Comment on selection')).toBeDisabled();
    act(() => select(live, 'old index'));
    expect(button('Comment on selection')).toBeEnabled();
    await userEvent.click(button('Comment on selection'));
    expect(onRequestComment).toHaveBeenCalledTimes(1);
  });

  it('has no "Comment on selection" button when nothing can answer the request', () => {
    renderEditor();
    expect(within(toolbar()).queryByRole('button', { name: 'Comment on selection' })).not.toBeInTheDocument();
  });

  it('leaves Mod+Alt+M alone when nothing can answer the request', () => {
    const { content, live } = renderEditor();
    act(() => select(live, 'old index'));
    const allowed = fireEvent.keyDown(content, { key: 'm', code: 'KeyM', keyCode: 77, ctrlKey: true, altKey: true });
    expect(allowed).toBe(true);
  });

  it('requests a comment with Mod+Alt+M, and only with a selection', () => {
    const onRequestComment = vi.fn();
    const { content, live } = renderEditor({ onRequestComment });
    fireEvent.keyDown(content, { key: 'm', code: 'KeyM', keyCode: 77, ctrlKey: true, altKey: true });
    expect(onRequestComment).not.toHaveBeenCalled();
    act(() => select(live, 'old index'));
    fireEvent.keyDown(content, { key: 'm', code: 'KeyM', keyCode: 77, ctrlKey: true, altKey: true });
    expect(onRequestComment).toHaveBeenCalledTimes(1);
  });

  it('adds the comment mark when the application answers the request', () => {
    const { live, handle } = renderEditor();
    act(() => select(live, 'old index'));
    act(() => {
      expect(handle().addComment('m9')).toBe(true);
    });
    expect(JSON.stringify(handle().getDocument())).toContain('"commentId":"m9"');
  });
});

describe('proposed edits in the editor', () => {
  const proposal = {
    id: 'x-1',
    number: 1,
    target: { kind: 'range' as const, anchor: { blockId: 'intro', start: 10, end: 30, quote: '6 of 10 tests passed' }, code: false },
    replacement: 'Six of ten passed',
    commentIds: [],
  };

  it('draws a proposal without changing the document, and reports the choice made on it', async () => {
    const onChange = vi.fn();
    const onProposalChoice = vi.fn();
    const { content } = renderEditor({ proposals: [proposal], onChange, onProposalChoice });

    expect(content.querySelector('.proposal-removed')).toHaveTextContent('6 of 10 tests passed');
    await userEvent.click(within(content).getByRole('button', { name: 'Accept edit 1' }));

    expect(onProposalChoice).toHaveBeenCalledWith('x-1', 'accept');
    expect(onChange).not.toHaveBeenCalled();
  });

  it('reports a proposal whose text is not there as unplaced', () => {
    const onProposalsUnplaced = vi.fn();
    renderEditor({ proposals: [{ ...proposal, target: { ...proposal.target, anchor: { ...proposal.target.anchor, quote: 'something else' } } }], onProposalsUnplaced });

    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-1']);
  });

  it('highlights the comment that was chosen', () => {
    const { content } = renderEditor({ comments: [{ id: 'm1', number: 1, status: 'pending' }], selectedCommentId: 'm1' });

    expect(within(content).getByText('We moved.')).toHaveClass('comment-mark--selected');
  });

  it('puts the caret after the selected text and focuses the editor, so that writing goes on after it', async () => {
    const { handle, live, content } = renderEditor();
    act(() => select(live, 'old index'));

    act(() => handle().focusAfterSelection());

    const { from, to, empty } = live.state.selection;
    expect(empty).toBe(true);
    expect(from).toBe(to);
    expect(live.state.doc.textBetween(from - 9, from)).toBe('old index');
    await waitFor(() => expect(content).toHaveFocus());
  });

  it('places an offered edit and takes it back through the handle, each in one step', () => {
    const { handle, live } = renderEditor();
    const target = { kind: 'blocks' as const, blockIds: ['intro'], quote: 'We moved. 6 of 10 tests passed. Fine.', inPlace: false };

    act(() => {
      expect(handle().replaceProposal({ target, replacement: 'Short.', commentIds: ['m1'] })).toEqual({ status: 'replaced' });
    });
    expect(live.state.doc.child(1).textContent).toBe('Short.');
    act(() => {
      expect(handle().replaceComment('m1', 'We moved. Fine.', { kind: 'blocks', blockIds: ['intro'], inPlace: false }, 'Short.')).toEqual({ status: 'replaced' });
    });
    expect(live.state.doc.child(1).textContent).toBe('We moved. Fine.');
    expect(handle().scrollToProposal('x-9')).toBe(false);
  });
});

describe('the button that comes up beside selected text', () => {
  const floating = () => screen.queryByRole('button', { name: 'Comment on selection', description: '' }) ?? null;
  /** What a person does: the article has the focus, and text is selected in it. */
  const selectWithFocus = (live: TiptapEditor, needle: string) => {
    (live.view.dom as HTMLElement).focus();
    select(live, needle);
  };
  const beside = () => document.querySelector<HTMLElement>('.selection-comment__button');

  it('is not there unless the editor was asked for one', () => {
    const { live } = renderEditor({ onRequestComment: vi.fn() });
    act(() => {
      selectWithFocus(live, 'old index');
    });

    expect(beside()).toBeNull();
    expect(floating()).not.toBeNull();
  });

  it('comes up with a selection that holds text while the article has the focus, and goes when the selection does', () => {
    const { live } = renderEditor({ onRequestComment: vi.fn(), floatingComment: 'above' });
    expect(beside()).toBeNull();

    act(() => {
      selectWithFocus(live, 'old index');
    });
    expect(beside()).not.toBeNull();
    expect(beside()).toHaveAccessibleName('Comment on selection');

    act(() => placeCaret(live, 3));
    expect(beside()).toBeNull();
  });

  it('does not come up for a selection of nothing but space', () => {
    const { live } = renderEditor({ onRequestComment: vi.fn(), floatingComment: 'above', initialDocument: doc(paragraph('a', text('One.  '), text('Two.'))) });
    act(() => {
      (live.view.dom as HTMLElement).focus();
      const { from } = rangeOf(live, 'One.');
      live.commands.setTextSelection({ from: from + 4, to: from + 6 });
    });

    expect(beside()).toBeNull();
  });

  it('is gone once the focus is somewhere else, and stays while the button itself has it', () => {
    const { live } = renderEditor({ onRequestComment: vi.fn(), floatingComment: 'above' });
    act(() => {
      selectWithFocus(live, 'old index');
    });
    const button = beside() as HTMLElement;

    act(() => button.focus());
    expect(beside()).not.toBeNull();

    act(() => {
      button.blur();
      (live.view.dom as HTMLElement).blur();
    });
    expect(beside()).toBeNull();
  });

  it('asks for a comment when it is pressed, without taking the focus or the selection away from the article', () => {
    const onRequestComment = vi.fn();
    const { live } = renderEditor({ onRequestComment, floatingComment: 'above' });
    act(() => {
      selectWithFocus(live, 'old index');
    });
    const { from, to } = live.state.selection;

    const press = fireEvent.mouseDown(beside() as HTMLElement);
    fireEvent.click(beside() as HTMLElement);

    // A press whose default is prevented does not move the focus.
    expect(press).toBe(false);
    expect(onRequestComment).toHaveBeenCalledTimes(1);
    expect(live.state.selection.from).toBe(from);
    expect(live.state.selection.to).toBe(to);
  });

  it('is replaced by the box a comment is written in while there is one, which stays where the selection was', () => {
    const { live, rerender } = renderEditor({ onRequestComment: vi.fn(), floatingComment: 'above' });
    act(() => {
      selectWithFocus(live, 'old index');
    });

    rerender(<Editor ariaLabel="Article" initialDocument={article()} onRequestComment={vi.fn()} floatingComment="above" composer={<form aria-label="New comment" />} />);

    expect(beside()).toBeNull();
    expect(screen.getByRole('form', { name: 'New comment' }).closest('.selection-comment__box')).not.toBeNull();
    act(() => placeCaret(live, 3));
    expect(screen.getByRole('form', { name: 'New comment' })).toBeInTheDocument();
  });

  it('is in the margin, beside the sheet, when there is one, and the column is a labelled region that is given where the comments start', () => {
    const margin = vi.fn(() => <p>Cards</p>);
    const { live } = renderEditor({ onRequestComment: vi.fn(), floatingComment: 'above', margin });
    act(() => {
      selectWithFocus(live, 'old index');
    });

    const column = screen.getByRole('region', { name: 'Comments beside the text' });
    expect(within(column).getByText('Cards')).toBeInTheDocument();
    expect(beside()?.closest('.selection-comment')).toHaveClass('selection-comment--beside');
    expect(column).toContainElement(beside());
    expect(margin).toHaveBeenCalledWith(expect.any(Map));
  });

  it('is at the edge of the sheet for a phone', () => {
    const { live } = renderEditor({ onRequestComment: vi.fn(), floatingComment: 'edge' });
    act(() => {
      selectWithFocus(live, 'old index');
    });

    expect(beside()?.closest('.selection-comment')).toHaveClass('selection-comment--edge');
  });

  it('is not offered in an editor that is only read', () => {
    renderEditor({ readOnly: true, floatingComment: 'above' });

    expect(beside()).toBeNull();
  });
});
