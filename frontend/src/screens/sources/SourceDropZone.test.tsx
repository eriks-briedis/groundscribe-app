import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { dragOf } from '@/test/sourcesScreen';

import { SourceDropZone } from './SourceDropZone';

const file = (name: string) => new File(['text'], name);

function large() {
  const onFiles = vi.fn();
  const onPaste = vi.fn();
  const { container } = render(<SourceDropZone variant="large" onFiles={onFiles} onPaste={onPaste} />);
  return { onFiles, onPaste, zone: container.querySelector('.drop-zone') as HTMLElement };
}

describe('the large drop zone', () => {
  it('says where to drop, which formats are read, and offers the two buttons', () => {
    large();

    expect(screen.getByText('Drop files here')).toBeInTheDocument();
    expect(screen.getByText('Markdown, text, PDF, Word, CSV. Other types are stored and can be cited by hand.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Choose files' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Paste text' })).toBeInTheDocument();
  });

  it('hands over every file dropped on it', async () => {
    const { onFiles, zone } = large();
    const files = [file('eval-run-notes.md'), file('retrieval-results.csv')];

    fireEvent.drop(zone, dragOf(...files));

    await waitFor(() => expect(onFiles).toHaveBeenCalledWith(files));
  });

  it('hands over the files inside a dropped folder when the browser can read it', async () => {
    const { onFiles, zone } = large();
    const inside = { isFile: true, name: 'a.md', file: (done: (file: File) => void) => done(file('a.md')) };
    const batches = [[inside], []];
    const folder = { isFile: false, name: 'notes', createReader: () => ({ readEntries: (done: (entries: unknown[]) => void) => done(batches.shift() ?? []) }) };

    fireEvent.drop(zone, { dataTransfer: { types: ['Files'], files: [file('notes')], items: [{ kind: 'file', webkitGetAsEntry: () => folder }] } });

    await waitFor(() => expect(onFiles).toHaveBeenCalledTimes(1));
    expect(onFiles.mock.calls[0]?.[0].map((entry: File) => entry.name)).toEqual(['a.md']);
  });

  it('is marked while files are dragged over it, and not by dragged text', () => {
    const { zone } = large();

    fireEvent.dragEnter(zone, { dataTransfer: { types: ['text/plain'], files: [] } });
    expect(zone).not.toHaveClass('drop-zone--over');
    fireEvent.dragEnter(zone, dragOf(file('a.md')));
    expect(zone).toHaveClass('drop-zone--over');
    fireEvent.dragLeave(zone, dragOf(file('a.md')));
    expect(zone).not.toHaveClass('drop-zone--over');
  });

  it('ignores dragged text when it is dropped', () => {
    const { onFiles, zone } = large();

    fireEvent.drop(zone, { dataTransfer: { types: ['text/plain'], files: [] } });

    expect(onFiles).not.toHaveBeenCalled();
  });

  it('hands over the files chosen with Choose files', async () => {
    const { onFiles, zone } = large();
    const chosen = [file('a.md'), file('b.md')];

    await userEvent.upload(zone.querySelector('input[type="file"]') as HTMLInputElement, chosen);

    expect(onFiles).toHaveBeenCalledWith(chosen);
  });

  it('asks to paste text when the button is pressed', async () => {
    const { onPaste } = large();

    await userEvent.click(screen.getByRole('button', { name: 'Paste text' }));

    expect(onPaste).toHaveBeenCalled();
  });

  it('is not a tab stop itself: only its two buttons are', async () => {
    large();
    const user = userEvent.setup();

    await user.tab();
    expect(screen.getByRole('button', { name: 'Choose files' })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Paste text' })).toHaveFocus();
    await user.tab();
    expect(document.body).toHaveFocus();
  });
});

describe('the page-wide drop zone', () => {
  function page() {
    const onFiles = vi.fn();
    render(
      <SourceDropZone variant="page" overlayText="Drop to add as sources" onFiles={onFiles}>
        <p>The page</p>
      </SourceDropZone>,
    );
    return onFiles;
  }

  it('shows its children and no overlay until files are dragged over the window', () => {
    page();

    expect(screen.getByText('The page')).toBeInTheDocument();
    expect(screen.queryByText('Drop to add as sources')).not.toBeInTheDocument();
    fireEvent.dragEnter(window, dragOf(file('a.md')));
    expect(screen.getByText('Drop to add as sources')).toBeInTheDocument();
  });

  it('hands over what is dropped anywhere on the window', async () => {
    const onFiles = page();
    const files = [file('a.md')];

    fireEvent.drop(screen.getByText('The page'), dragOf(...files));

    await waitFor(() => expect(onFiles).toHaveBeenCalledWith(files));
  });

  it('stops listening when it goes', async () => {
    const onFiles = vi.fn();
    const { unmount } = render(
      <SourceDropZone variant="page" overlayText="Drop to add as sources" onFiles={onFiles}>
        <p>The page</p>
      </SourceDropZone>,
    );

    unmount();
    fireEvent.drop(window, dragOf(file('a.md')));
    await new Promise((settle) => setTimeout(settle, 20));

    expect(onFiles).not.toHaveBeenCalled();
  });

  it('takes no notice of dragged text', () => {
    const onFiles = page();

    fireEvent.dragEnter(window, { dataTransfer: { types: ['text/plain'], files: [] } });
    fireEvent.drop(window, { dataTransfer: { types: ['text/plain'], files: [] } });

    expect(screen.queryByText('Drop to add as sources')).not.toBeInTheDocument();
    expect(onFiles).not.toHaveBeenCalled();
  });
});
