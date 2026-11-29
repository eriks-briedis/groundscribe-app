import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { stubLayout } from '@/editor/testing';
import { fakeEventSource } from '@/test/backend';
import { fakeSaving } from '@/test/claims';
import { articleBackend, liveEditor, openEditor } from '@/test/editorScreen';
import { created, heldUploads, readingSource, source, sourceRevision } from '@/test/sources';
import { dragOf, pickerIn } from '@/test/sourcesScreen';

import type { ProjectSources } from '../sources/useProjectSources';

import { SourcesRail } from './SourcesRail';

beforeEach(() => {
  localStorage.clear();
  stubLayout();
});

afterEach(() => vi.unstubAllGlobals());

const file = (name: string) => new File(['text'], name);
const rail = () => within(screen.getByRole('complementary'));

const NOTES = source({ id: 's-1', name: 'eval-run-notes.md' });
const RESULTS = source({ id: 's-2', name: 'retrieval-results.csv' });

/** Files dropped on an element, or on the window when none is given. */
const dropOn = (target: Window | Element, ...files: File[]) => fireEvent.drop(target, dragOf(...files));

describe('the sources in the rail', () => {
  it('lists the sources by name, each a link to that source on the Sources screen', async () => {
    articleBackend(undefined, { '/projects/p-1/sources': [NOTES, RESULTS] });
    await openEditor();

    expect(await rail().findByRole('link', { name: 'eval-run-notes.md' })).toHaveAttribute('href', '/projects/p-1/sources?source=s-1');
    expect(rail().getByRole('link', { name: 'retrieval-results.csv' })).toHaveAttribute('href', '/projects/p-1/sources?source=s-2');
    expect(rail().queryByText(/No sources yet/)).not.toBeInTheDocument();
  });

  it('says there are none and where to drop files when the project has no sources', async () => {
    articleBackend();
    await openEditor();

    expect(await rail().findByText('No sources yet. Drop files anywhere on this page.')).toBeInTheDocument();
  });

  it('marks a source that is being read with a spinner and one that could not be read with a warning', async () => {
    fakeEventSource();
    articleBackend(undefined, {
      '/projects/p-1/sources': [
        readingSource('s-3', 'design-doc-v3.pdf'),
        source({ id: 's-4', name: 'whiteboard-photo.png', revision: sourceRevision({ status: 'unreadable' }) }),
        source({ id: 's-5', name: 'old-draft.docx', revision: sourceRevision({ status: 'failed' }) }),
        NOTES,
      ],
    });
    await openEditor();

    const reading = (await rail().findByRole('link', { name: 'design-doc-v3.pdf' })).closest('li') as HTMLElement;
    expect(within(reading).getByRole('status')).toHaveTextContent('Reading…');
    const unreadable = rail().getByRole('link', { name: 'whiteboard-photo.png' }).closest('li') as HTMLElement;
    expect(within(unreadable).getByRole('img', { name: 'Not readable' })).toBeInTheDocument();
    const failed = rail().getByRole('link', { name: 'old-draft.docx' }).closest('li') as HTMLElement;
    expect(within(failed).getByRole('img', { name: 'Could not be processed' })).toBeInTheDocument();
    const ready = rail().getByRole('link', { name: 'eval-run-notes.md' }).closest('li') as HTMLElement;
    expect(within(ready).queryByRole('img')).not.toBeInTheDocument();
    expect(within(ready).queryByRole('status')).not.toBeInTheDocument();
  });

  it('says the sources could not be loaded and tries again on request', async () => {
    let up = false;
    articleBackend(undefined, { '/projects/p-1/sources': () => (up ? [NOTES] : new Response(JSON.stringify({ detail: 'Busy.' }), { status: 500 })) });
    await openEditor();

    await rail().findByText('The sources could not be loaded.');
    up = true;
    await userEvent.click(within(rail().getByRole('region', { name: 'Sources' })).getByRole('button', { name: 'Try again' }));

    expect(await rail().findByRole('link', { name: 'eval-run-notes.md' })).toBeInTheDocument();
  });
});

describe('leaving the editor from the rail', () => {
  it('lets the text be sent before a source\'s link opens the Sources screen', async () => {
    const saving = fakeSaving({ status: 'saving' });
    const none = { sources: [NOTES], uploads: [], batch: null, loading: false, error: null, reload: vi.fn(), add: vi.fn(), paste: vi.fn() } as unknown as ProjectSources;
    render(<SourcesRail projectId="p-1" sources={none} saving={saving} />);

    await userEvent.click(screen.getByRole('link', { name: 'eval-run-notes.md' }));

    expect(saving.saveBeforeLeaving).toHaveBeenCalledTimes(1);
  });
});

describe('adding sources from the rail', () => {
  it('uploads the files chosen with Add sources, shows them while they go, and says how many arrived', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();
    await rail().findByText('No sources yet. Drop files anywhere on this page.');

    await userEvent.upload(pickerIn(screen.getByRole('complementary')), [file('eval-run-notes.md'), file('retrieval-results.csv')]);

    expect(await rail().findByText('eval-run-notes.md')).toBeInTheDocument();
    expect(rail().getAllByText('Uploading…')).toHaveLength(2);
    await waitFor(() => expect(uploads.held).toHaveLength(1));
    await uploads.accept(0);
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    await uploads.accept(1);

    expect(await rail().findByRole('link', { name: 'retrieval-results.csv' })).toBeInTheDocument();
    expect(await rail().findByText('Added 2 files.')).toBeInTheDocument();
  });

  it('opens the file picker from the Add sources button', async () => {
    articleBackend();
    await openEditor();
    const input = pickerIn(screen.getByRole('complementary'));
    const opened = vi.spyOn(input, 'click');

    await userEvent.click(rail().getByRole('button', { name: 'Add sources' }));

    expect(opened).toHaveBeenCalled();
  });

  it('says how many were added and how many were not when some are refused', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();

    dropOn(window, file('design-doc-v3.pdf'), file('eval-run-notes.md'));
    await waitFor(() => expect(uploads.held).toHaveLength(1));
    await uploads.refuse(0, 413, 'Files up to 25 MB can be added.');
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    await uploads.accept(1);

    expect(await rail().findByText('Added 1 file. 1 could not be added.')).toBeInTheDocument();
    expect(rail().getByRole('img', { name: 'Not added: Files up to 25 MB can be added.' })).toBeInTheDocument();
  });

  it('sends a refused file again, or drops it, from the rail', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();

    dropOn(window, file('design-doc-v3.pdf'));
    await waitFor(() => expect(uploads.held).toHaveLength(1));
    await uploads.refuse(0, 413, 'Files up to 25 MB can be added.');
    await userEvent.click(await rail().findByRole('button', { name: 'Try again with design-doc-v3.pdf' }));
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    await uploads.refuse(1, 413, 'Files up to 25 MB can be added.');
    await userEvent.click(await rail().findByRole('button', { name: 'Remove design-doc-v3.pdf' }));

    expect(rail().queryByText('design-doc-v3.pdf')).not.toBeInTheDocument();
  });

  it('adds pasted text as a source without leaving the editor', async () => {
    articleBackend(undefined, { '/projects/p-1/sources/text': () => created(source({ id: 's-9', name: 'Pasted notes' })) });
    await openEditor();

    await userEvent.click(rail().getByRole('button', { name: 'Paste text' }));
    const dialog = screen.getByRole('dialog', { name: 'Paste text' });
    await userEvent.click(within(dialog).getByLabelText('Text'));
    await userEvent.paste('Suite: retrieval-v2. 6 of 10 tests passed.');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }));

    expect(await rail().findByRole('link', { name: 'Pasted notes' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Article' })).toBeInTheDocument();
  });

  it('leads to the Sources screen from the header, for the window where the rail is hidden', async () => {
    articleBackend();
    await openEditor();

    const header = within(screen.getAllByRole('banner')[0] as HTMLElement);
    expect(header.getByRole('link', { name: 'Add sources' })).toHaveAttribute('href', '/projects/p-1/sources');
  });
});

describe('dropping files anywhere on the page', () => {
  it('uploads files dropped on the article sheet and leaves the article as it was', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();
    const before = JSON.stringify(liveEditor().getJSON());

    dropOn(screen.getByRole('textbox', { name: 'Article' }), file('eval-run-notes.md'));

    await waitFor(() => expect(uploads.held).toHaveLength(1));
    expect(uploads.held[0]?.name).toBe('eval-run-notes.md');
    expect(JSON.stringify(liveEditor().getJSON())).toBe(before);
    expect(await rail().findByText('eval-run-notes.md')).toBeInTheDocument();
  });

  it('takes the drop before the editor sees it', async () => {
    articleBackend();
    await openEditor();
    const reached = vi.fn();
    screen.getByRole('textbox', { name: 'Article' }).addEventListener('drop', reached);

    dropOn(screen.getByRole('textbox', { name: 'Article' }), file('eval-run-notes.md'));

    expect(reached).not.toHaveBeenCalled();
  });

  it('shows an overlay while files are dragged over the window and takes it away on a drop', async () => {
    articleBackend();
    await openEditor();
    expect(screen.queryByText('Drop to add as sources')).not.toBeInTheDocument();

    fireEvent.dragEnter(window, dragOf(file('eval-run-notes.md')));
    expect(screen.getByText('Drop to add as sources')).toBeInTheDocument();

    dropOn(window, file('eval-run-notes.md'));
    expect(screen.queryByText('Drop to add as sources')).not.toBeInTheDocument();
  });

  it('takes the overlay away when the drag leaves the window', async () => {
    articleBackend();
    await openEditor();

    fireEvent.dragEnter(window, dragOf(file('a.md')));
    fireEvent.dragEnter(screen.getByRole('textbox', { name: 'Article' }), dragOf(file('a.md')));
    fireEvent.dragLeave(screen.getByRole('textbox', { name: 'Article' }), dragOf(file('a.md')));
    expect(screen.getByText('Drop to add as sources')).toBeInTheDocument();
    fireEvent.dragLeave(window, dragOf(file('a.md')));

    expect(screen.queryByText('Drop to add as sources')).not.toBeInTheDocument();
  });

  it('does not react to dragging text, so text can still be dragged inside the editor', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();
    const dragged = { dataTransfer: { types: ['text/plain', 'text/html'], files: [] } };
    const sheet = screen.getByRole('textbox', { name: 'Article' });
    const reached = vi.fn();
    sheet.addEventListener('dragover', reached);

    fireEvent.dragEnter(sheet, dragged);
    fireEvent.dragOver(sheet, dragged);

    expect(screen.queryByText('Drop to add as sources')).not.toBeInTheDocument();
    expect(reached).toHaveBeenCalled();
    expect(uploads.held).toHaveLength(0);
  });

  it('lets the browser drop files by cancelling the drag over the page', async () => {
    articleBackend();
    await openEditor();

    const notCancelled = fireEvent.dragOver(window, dragOf(file('a.md')));

    expect(notCancelled).toBe(false);
  });

  it('keeps typing and saving undisturbed while files upload: no dialog, focus stays in the article', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();
    const sheet = screen.getByRole('textbox', { name: 'Article' });
    sheet.focus();

    dropOn(window, file('eval-run-notes.md'));
    await waitFor(() => expect(uploads.held).toHaveLength(1));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(sheet).toHaveFocus();
  });
});
