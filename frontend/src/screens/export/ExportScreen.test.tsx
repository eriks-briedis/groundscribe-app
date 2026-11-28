import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument, StoredDocument } from '@/api/projects';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal } from '@/test/backend';
import { plantBackup } from '@/test/backups';
import { article, project, revision } from '@/test/projects';

const TITLE = 'Notes on a failed retrieval eval';
const FILE = 'notes-on-a-failed-retrieval-eval.md';

const paragraph = (id: string, text: string) => ({ type: 'paragraph', attrs: { id }, content: [{ type: 'text', text }] });

const WITH_TODO: StoredDocument = {
  ...article(TITLE, 'Four of our retrieval tests failed on the new index.'),
  content: [
    ...(article(TITLE, 'Four of our retrieval tests failed on the new index.').content as object[]),
    paragraph('p-2', 'TODO: rerun with chunk overlap'),
  ],
};

const MARKDOWN = `# ${TITLE}\n\nFour of our retrieval tests failed on the new index.\n\nTODO: rerun with chunk overlap\n`;
const MARKDOWN_WITHOUT_TODO = `# ${TITLE}\n\nFour of our retrieval tests failed on the new index.\n`;

const EMPTY: StoredDocument = { type: 'doc', content: [{ type: 'paragraph', attrs: { id: 'p-1' } }] };

function opened(document: StoredDocument = WITH_TODO, title = TITLE): OpenedDocument {
  return { project: project({ id: 'p-1', title }), document, etag: 'etag-7', revision: revision(7) };
}

async function openExport(served: OpenedDocument = opened()) {
  backendFor(WRITER, { '/projects/p-1/document': served });
  openApp('/projects/p-1/export');
  await screen.findByRole('heading', { name: 'Export' });
}

const preview = () => screen.getByRole('region', { name: `Contents of ${FILE}` });

/** The text of a file the page made; jsdom's `Blob` has no `text()`. */
function textOf(blob: Blob | undefined): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob ?? new Blob());
  });
}

function stubClipboard(writeText: (text: string) => Promise<void>) {
  vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
}

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the notice about unsaved text', () => {
  const NOTICE = 'This browser has changes to this article that are not saved yet, so they are not shown here.';

  it('is shown above the export, with a way to the editor, when this browser holds text that is not saved', async () => {
    plantBackup(WRITER.id, 'p-1', 'tab-b', { baseEtag: 'etag-7', document: WITH_TODO, storedAt: '2026-03-01T10:00:00Z' });
    await openExport();

    const notice = screen.getByText(NOTICE).closest('[role="status"]') as HTMLElement;
    expect(within(notice).getByRole('link', { name: 'Open the editor' })).toHaveAttribute('href', '/projects/p-1/editor');
    expect(notice.compareDocumentPosition(screen.getByRole('heading', { name: 'Export' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('is not shown for text that somebody else kept in this browser', async () => {
    plantBackup('u-writer2', 'p-1', 'tab-b', { baseEtag: 'etag-7', document: WITH_TODO, storedAt: '2026-03-01T10:00:00Z' });
    await openExport();

    expect(screen.queryByText(NOTICE)).not.toBeInTheDocument();
  });

  it('is not shown when nothing is kept', async () => {
    localStorage.clear();
    await openExport();

    expect(screen.queryByText(NOTICE)).not.toBeInTheDocument();
  });
});

describe('the note about what Markdown leaves out', () => {
  it('says so under the options', async () => {
    await openExport();

    expect(
      screen.getByText(
        'Markdown cannot keep empty lines between paragraphs or a line break at the very end of a paragraph; they are left out.',
      ),
    ).toHaveClass('muted');
  });
});

describe('the page', () => {
  it('names the article and the revision it is exported from, and leads back to the editor', async () => {
    await openExport();

    // The heading block above the options is a banner to the test library too; the page's header comes first.
    const header = screen.getAllByRole('banner')[0] as HTMLElement;
    expect(within(header).getByText(TITLE)).toBeInTheDocument();
    expect(within(header).getByText('Saved, revision 7')).toBeInTheDocument();
    expect(within(header).getByRole('link', { name: 'Back to editor' })).toHaveAttribute('href', '/projects/p-1/editor');
    expect(screen.getByText('Markdown, from revision 7. No model call, no score and no approval step.')).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe(`${TITLE} — export · GroundScribe`));
  });

  it('offers only the options that exist: visible TODO markers, on', async () => {
    await openExport();

    const todo = screen.getByRole('checkbox', { name: 'Visible TODO markers' });
    expect(todo).toBeChecked();
    expect(todo).toHaveAccessibleDescription('Lines that start with TODO: stay in the file.');
    expect(screen.getAllByRole('checkbox')).toHaveLength(1);
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    expect(screen.queryByText(/Evidence annotations|Pending comments|Open items/)).not.toBeInTheDocument();
  });
});

describe('the preview', () => {
  it('shows the Markdown of the saved article under the name of the file', async () => {
    await openExport();

    expect(preview().tagName).toBe('PRE');
    expect(preview()).toHaveTextContent(MARKDOWN, { normalizeWhitespace: false });
    expect(screen.getByText(FILE)).toBeInTheDocument();
    expect(screen.getByText('Preview of the exported file')).toBeInTheDocument();
  });

  it('drops the TODO lines at once when the option is turned off, and brings them back', async () => {
    await openExport();

    await userEvent.click(screen.getByRole('checkbox', { name: 'Visible TODO markers' }));
    expect(preview()).toHaveTextContent(MARKDOWN_WITHOUT_TODO, { normalizeWhitespace: false });
    expect(preview()).not.toHaveTextContent('TODO:');

    await userEvent.click(screen.getByRole('checkbox', { name: 'Visible TODO markers' }));
    expect(preview()).toHaveTextContent(MARKDOWN, { normalizeWhitespace: false });
  });

  it('is named after the title, with letters of every script kept', async () => {
    backendFor(WRITER, { '/projects/p-1/document': opened(WITH_TODO, 'Über: Prüfung (2026)') });
    openApp('/projects/p-1/export');

    expect(await screen.findByText('über-prüfung-2026.md')).toBeInTheDocument();
  });

  it('says an empty article is empty, and exports it anyway', async () => {
    await openExport(opened(EMPTY));

    expect(screen.getByText('This article is empty.')).toBeInTheDocument();
    expect(preview()).toBeEmptyDOMElement();
    expect(screen.getByRole('button', { name: 'Download .md' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Copy Markdown' })).toBeEnabled();
  });

  it('does not say an article with text is empty', async () => {
    await openExport();

    expect(screen.queryByText('This article is empty.')).not.toBeInTheDocument();
  });

  it('says a document it cannot read could not be opened, instead of failing the page', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    backendFor(WRITER, { '/projects/p-1/document': opened({ type: 'doc', content: [{ type: 'table' }] }) });
    openApp('/projects/p-1/export');

    expect(await screen.findByText('This document could not be opened')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to editor' })).toBeInTheDocument();
  });
});

describe('downloading', () => {
  const clicked: { download: string; href: string }[] = [];
  let blobs: Blob[];
  let revoked: string[];

  beforeEach(() => {
    clicked.length = 0;
    blobs = [];
    revoked = [];
    URL.createObjectURL = vi.fn((blob: Blob | MediaSource) => {
      blobs.push(blob as Blob);
      return 'blob:groundscribe-test';
    });
    URL.revokeObjectURL = vi.fn((url: string) => void revoked.push(url));
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push({ download: this.download, href: this.href });
    });
  });

  it('hands the browser a Markdown file named after the title, then lets the address go', async () => {
    await openExport();

    await userEvent.click(screen.getByRole('button', { name: 'Download .md' }));

    expect(clicked).toEqual([{ download: FILE, href: 'blob:groundscribe-test' }]);
    expect(blobs).toHaveLength(1);
    expect(blobs[0]?.type).toBe('text/markdown;charset=utf-8');
    expect(await textOf(blobs[0])).toBe(MARKDOWN);
    expect(revoked).toEqual(['blob:groundscribe-test']);
    expect(document.querySelector('a[download]')).toBeNull();
  });

  it('downloads what the preview shows', async () => {
    await openExport();

    await userEvent.click(screen.getByRole('checkbox', { name: 'Visible TODO markers' }));
    await userEvent.click(screen.getByRole('button', { name: 'Download .md' }));

    expect(await textOf(blobs[0])).toBe(MARKDOWN_WITHOUT_TODO);
  });

  it('sends an empty file for an empty article', async () => {
    await openExport(opened(EMPTY));

    await userEvent.click(screen.getByRole('button', { name: 'Download .md' }));

    expect(await textOf(blobs[0])).toBe('');
    expect(clicked[0]?.download).toBe(FILE);
  });
});

describe('copying', () => {
  it('puts the Markdown on the clipboard and says so', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    stubClipboard(writeText);
    await openExport();

    await userEvent.click(screen.getByRole('button', { name: 'Copy Markdown' }));

    expect(writeText).toHaveBeenCalledWith(MARKDOWN);
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Copied'));
  });

  it('copies what the preview shows', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    stubClipboard(writeText);
    await openExport();

    await userEvent.click(screen.getByRole('checkbox', { name: 'Visible TODO markers' }));
    await userEvent.click(screen.getByRole('button', { name: 'Copy Markdown' }));

    expect(writeText).toHaveBeenCalledWith(MARKDOWN_WITHOUT_TODO);
  });

  it('selects the text and asks for Ctrl+C when the clipboard cannot be written to', async () => {
    stubClipboard(() => Promise.reject(new Error('denied')));
    await openExport();

    await userEvent.click(screen.getByRole('button', { name: 'Copy Markdown' }));

    expect(await screen.findByText('Press Ctrl+C to copy')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Press Ctrl+C to copy');
    expect(window.getSelection()?.toString()).toBe(MARKDOWN);
  });

  it('asks for ⌘C on an Apple platform', async () => {
    vi.stubGlobal('navigator', { ...navigator, platform: 'MacIntel', clipboard: { writeText: () => Promise.reject(new Error('denied')) } });
    await openExport();

    await userEvent.click(screen.getByRole('button', { name: 'Copy Markdown' }));

    expect(await screen.findByText('Press ⌘C to copy')).toBeInTheDocument();
  });

  it('does the same when there is no clipboard at all', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: undefined });
    await openExport();

    await userEvent.click(screen.getByRole('button', { name: 'Copy Markdown' }));

    expect(await screen.findByText('Press Ctrl+C to copy')).toBeInTheDocument();
  });

  it('takes the message back when the text it was about changes', async () => {
    stubClipboard(() => Promise.reject(new Error('denied')));
    await openExport();
    await userEvent.click(screen.getByRole('button', { name: 'Copy Markdown' }));
    await screen.findByText('Press Ctrl+C to copy');

    await userEvent.click(screen.getByRole('checkbox', { name: 'Visible TODO markers' }));

    expect(screen.getByRole('status')).toBeEmptyDOMElement();
  });
});

describe('opening the page', () => {
  it('shows a spinner while the article is fetched', async () => {
    const request: { answer?: (opened: OpenedDocument) => void } = {};
    backendFor(WRITER, { '/projects/p-1/document': () => new Promise((resolve) => (request.answer = resolve)) });
    openApp('/projects/p-1/export');

    await waitFor(() => expect(request.answer).toBeDefined());
    expect(screen.getByRole('status')).toHaveTextContent('Opening the article');
    await act(async () => request.answer?.(opened()));
    expect(await screen.findByRole('heading', { name: 'Export' })).toBeInTheDocument();
  });

  it('says the page does not exist for a project that is not there', async () => {
    backendFor(WRITER, { '/projects/p-9/document': () => refusal(404, 'No such project.') });
    openApp('/projects/p-9/export');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(address()).toBe('/projects/p-9/export');
  });

  it('says why the article could not be opened and offers to try again', async () => {
    let up = false;
    backendFor(WRITER, { '/projects/p-1/document': () => (up ? opened() : refusal(500, 'Internal Server Error')) });
    openApp('/projects/p-1/export');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('This article could not be opened for export. Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await screen.findByRole('heading', { name: 'Export' })).toBeInTheDocument();
  });
});
