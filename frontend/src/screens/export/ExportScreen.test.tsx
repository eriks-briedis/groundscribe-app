import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal } from '@/test/backend';
import { plantBackup } from '@/test/backups';
import { claim, claimList, evidence } from '@/test/claims';
import { article, articleOut, project, revision } from '@/test/projects';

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
  return { article: articleOut({ title }), document, etag: 'etag-7', revision: revision(7) };
}

async function openExport(served: OpenedDocument = opened(), extra: Parameters<typeof backendFor>[1] = {}) {
  backendFor(WRITER, { '/projects/p-1/articles/a-1/document': served, ...extra });
  openApp('/projects/p-1/articles/a-1/export');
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
    plantBackup(WRITER.id, 'a-1', 'tab-b', { baseEtag: 'etag-7', document: WITH_TODO, storedAt: '2026-03-01T10:00:00Z' });
    await openExport();

    const notice = screen.getByText(NOTICE).closest('[role="status"]') as HTMLElement;
    expect(within(notice).getByRole('link', { name: 'Open the editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(notice.compareDocumentPosition(screen.getByRole('heading', { name: 'Export' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('is not shown for text that somebody else kept in this browser', async () => {
    plantBackup('u-writer2', 'a-1', 'tab-b', { baseEtag: 'etag-7', document: WITH_TODO, storedAt: '2026-03-01T10:00:00Z' });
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
    expect(within(header).getByRole('link', { name: 'Back to editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(screen.getByText('Markdown, from revision 7. No model call, no score and no approval step.')).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe(`${TITLE} — export · GroundScribe`));
  });

  it('names the project, which leads to its page, before the article', async () => {
    await openExport(opened(), { '/projects/p-1': project({ title: 'Retrieval evaluation' }) });

    const header = screen.getAllByRole('banner')[0] as HTMLElement;
    expect(await within(header).findByRole('link', { name: 'Retrieval evaluation' })).toHaveAttribute('href', '/projects/p-1');
  });

  it('offers only the options that exist: visible TODO markers, on', async () => {
    await openExport();

    const todo = screen.getByRole('checkbox', { name: 'Visible TODO markers' });
    expect(todo).toBeChecked();
    expect(todo).toHaveAccessibleDescription('Lines that start with TODO: and markers written as [TODO: …] stay in the file. 1 TODO marker in the article.');
    expect(screen.getAllByRole('checkbox')).toHaveLength(1);
    expect(screen.queryByText(/Pending comments|Open items/)).not.toBeInTheDocument();
  });

  it('counts the markers the article has, in the singular, the plural and for none', async () => {
    const many: StoredDocument = {
      ...WITH_TODO,
      content: [...(WITH_TODO.content as object[]), paragraph('p-3', 'Then [TODO: one] and [TODO: two] more.')],
    };
    await openExport(opened(many));
    expect(screen.getByRole('checkbox', { name: 'Visible TODO markers' })).toHaveAccessibleDescription(/3 TODO markers in the article\.$/);
  });

  it('says there are none when the article has none', async () => {
    await openExport(opened(article(TITLE, 'Four tests failed.')));

    expect(screen.getByRole('checkbox', { name: 'Visible TODO markers' })).toHaveAccessibleDescription(/There are none in the article\.$/);
  });

  it('offers to leave the evidence annotations out, which it does unless asked', async () => {
    await openExport(opened(), { '/projects/p-1/articles/a-1/claims': claimList([]) });

    const group = screen.getByRole('group', { name: 'Evidence annotations' });
    const leaveOut = within(group).getByRole('radio', { name: 'Leave out' });
    expect(leaveOut).toBeChecked();
    expect(leaveOut).toHaveAccessibleDescription('Clean prose only. Highlights and source links stay in GroundScribe.');
    await waitFor(() =>
      expect(within(group).getByRole('radio', { name: 'Add as footnotes' })).toHaveAccessibleDescription(
        'Each linked claim gets a footnote with the source file and location.',
      ),
    );
  });
});

const CLAIMED: StoredDocument = {
  type: 'doc',
  content: [
    { type: 'heading', attrs: { id: 'h-1', level: 1 }, content: [{ type: 'text', text: TITLE }] },
    {
      type: 'paragraph',
      attrs: { id: 'p-1' },
      content: [
        { type: 'text', text: '6 of 10 tests passed', marks: [{ type: 'claim', attrs: { claimId: 'c-1' } }] },
        { type: 'text', text: ', and ' },
        { type: 'text', text: 'the reranker was off', marks: [{ type: 'claim', attrs: { claimId: 'c-2' } }] },
        { type: 'text', text: '.' },
      ],
    },
  ],
};

const LINKED = claim({ id: 'c-1', state: 'evidence_linked', evidence: [evidence({ source_revision_ordinal: 3, locator: { line_start: 14, line_end: 14 } })] });
const FOUND_WRONG = claim({ id: 'c-2', state: 'contradicted', evidence: [evidence({ stance: 'contradicts' })] });

/** The footnotes option, once the claims it needs have been read. */
async function readyFootnotes() {
  const radio = screen.getByRole('radio', { name: 'Add as footnotes' });
  await waitFor(() => expect(radio).toBeEnabled());
  return radio;
}

describe('evidence annotations', () => {
  const claims = { '/projects/p-1/articles/a-1/claims': claimList([LINKED, FOUND_WRONG]) };

  it('adds a footnote for each linked claim, with the source file, its revision and the place, when asked', async () => {
    await openExport(opened(CLAIMED), claims);

    await userEvent.click(await readyFootnotes());

    await waitFor(() => expect(preview()).toHaveTextContent('6 of 10 tests passed[^1]'));
    expect(preview()).toHaveTextContent('[^1]: eval-run-notes.md, revision 3, line 14');
    expect(preview()).not.toHaveTextContent('[^2]');
  });

  it('writes clean prose until footnotes are asked for, and again when they are not', async () => {
    await openExport(opened(CLAIMED), claims);
    await waitFor(() => expect(preview()).toHaveTextContent('6 of 10 tests passed, and the reranker was off.'));
    expect(preview()).not.toHaveTextContent('[^1]');

    await userEvent.click(await readyFootnotes());
    await userEvent.click(screen.getByRole('radio', { name: 'Leave out' }));

    expect(preview()).not.toHaveTextContent('[^1]');
  });

  it('disables footnotes while the claims load, and offers them once they have', async () => {
    let answer: ((list: ReturnType<typeof claimList>) => void) | null = null;
    await openExport(opened(CLAIMED), { '/projects/p-1/articles/a-1/claims': () => new Promise((resolve) => (answer = resolve)) });

    const footnotes = screen.getByRole('radio', { name: 'Add as footnotes' });
    expect(footnotes).toBeDisabled();
    expect(footnotes).toHaveAccessibleDescription('Loading evidence…');
    expect(screen.getByRole('button', { name: 'Download .md' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Copy Markdown' })).toBeEnabled();

    // The claims may be asked for a moment after the screen is drawn: answering before that would answer nothing.
    await waitFor(() => expect(answer).not.toBeNull());
    await act(async () => answer?.(claimList([LINKED])));

    await waitFor(() => expect(footnotes).toBeEnabled());
    expect(footnotes).toHaveAccessibleDescription('Each linked claim gets a footnote with the source file and location.');
  });

  it('says footnotes are unavailable when the claims cannot be read, keeps the plain export, and reads them again on request', async () => {
    let working = false;
    await openExport(opened(CLAIMED), { '/projects/p-1/articles/a-1/claims': () => (working ? claimList([LINKED]) : refusal(500, 'Broken.')) });

    const footnotes = await screen.findByRole('radio', { name: 'Add as footnotes' });
    await waitFor(() => expect(footnotes).toHaveAccessibleDescription('Evidence could not be loaded, so footnotes are unavailable.'));
    expect(footnotes).toBeDisabled();
    expect(preview()).toHaveTextContent('6 of 10 tests passed, and the reranker was off.');
    expect(screen.getByRole('button', { name: 'Download .md' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Copy Markdown' })).toBeEnabled();

    working = true;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    await waitFor(() => expect(footnotes).toBeEnabled());
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
    await userEvent.click(footnotes);
    await waitFor(() => expect(preview()).toHaveTextContent('6 of 10 tests passed[^1]'));
  });
});

describe('the open items', () => {
  const withFindings = (findings: { contradicted: number; unsupported: number; needs_rechecking: number }) => {
    const served = opened();
    return { ...served, article: { ...served.article, findings } };
  };

  it('lists what is open in the revision, says it does not block export, and leads to the editor', async () => {
    await openExport(withFindings({ contradicted: 1, unsupported: 2, needs_rechecking: 3 }));

    const box = screen.getByRole('region', { name: 'Open items in this revision' });
    expect(within(box).getByText('For your information. Export is not blocked.')).toBeInTheDocument();
    expect(within(box).getByText('1 contradicted.')).toBeInTheDocument();
    expect(within(box).getByText('2 not supported by the supplied sources.')).toBeInTheDocument();
    expect(within(box).getByText('3 need rechecking.')).toBeInTheDocument();
    expect(box.querySelectorAll('svg')).toHaveLength(3);
    expect(within(box).getByRole('link', { name: 'Review in the editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
  });

  it('says "needs" for one claim and leaves out the kinds that are zero', async () => {
    await openExport(withFindings({ contradicted: 0, unsupported: 0, needs_rechecking: 1 }));

    const box = screen.getByRole('region', { name: 'Open items in this revision' });
    expect(within(box).getByText('1 needs rechecking.')).toBeInTheDocument();
    expect(within(box).queryByText(/contradicted|not supported/)).not.toBeInTheDocument();
  });

  it('is not shown when nothing is open', async () => {
    await openExport();

    expect(screen.queryByText('Open items in this revision')).not.toBeInTheDocument();
  });

  it('never disables Download or Copy', async () => {
    await openExport(withFindings({ contradicted: 4, unsupported: 4, needs_rechecking: 4 }));

    expect(screen.getByRole('button', { name: 'Download .md' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Copy Markdown' })).toBeEnabled();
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
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': opened(WITH_TODO, 'Über: Prüfung (2026)') });
    openApp('/projects/p-1/articles/a-1/export');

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
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': opened({ type: 'doc', content: [{ type: 'figure' }] }) });
    openApp('/projects/p-1/articles/a-1/export');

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
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': () => new Promise((resolve) => (request.answer = resolve)) });
    openApp('/projects/p-1/articles/a-1/export');

    await waitFor(() => expect(request.answer).toBeDefined());
    expect(screen.getByRole('status')).toHaveTextContent('Opening the article');
    await act(async () => request.answer?.(opened()));
    expect(await screen.findByRole('heading', { name: 'Export' })).toBeInTheDocument();
  });

  it('says the page does not exist for an article that is not there', async () => {
    backendFor(WRITER, { '/projects/p-9/articles/a-9/document': () => refusal(404, 'No such article.') });
    openApp('/projects/p-9/articles/a-9/export');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(address()).toBe('/projects/p-9/articles/a-9/export');
  });

  it('says why the article could not be opened and offers to try again', async () => {
    let up = false;
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': () => (up ? opened() : refusal(500, 'Internal Server Error')) });
    openApp('/projects/p-1/articles/a-1/export');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('This article could not be opened for export. Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await screen.findByRole('heading', { name: 'Export' })).toBeInTheDocument();
  });
});
