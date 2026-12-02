import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { address, openApp } from '@/test/app';
import { fakeEventSource, noContent, refusal, type RecordedRequest } from '@/test/backend';
import { articleSummary, project } from '@/test/projects';
import { created, detailOf, heldUploads, readingSource, source, sourceRevision } from '@/test/sources';
import { chooseFromMenu, dropOnTarget, inList, openSources, pickerIn, rowOf, sourcesBackend } from '@/test/sourcesScreen';

import { rememberArticle } from '../editor/lastArticle';

import { take, stash } from './pendingUploads';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
  take('p-1');
});

const file = (name: string, content = 'text') => new File([content], name);

const NOTES = source({ id: 's-1', name: 'eval-run-notes.md' });
const RESULTS = source({ id: 's-2', name: 'retrieval-results.csv', revision: sourceRevision({ locator_kind: 'row', segment_count: 11 }) });

describe('the page', () => {
  it('names the project and the screen, shows the heading and says what sources are for', async () => {
    sourcesBackend([NOTES]);
    await openSources();

    const header = screen.getAllByRole('banner')[0] as HTMLElement;
    expect(within(header).getByText(project().title)).toBeInTheDocument();
    expect(within(header).getByRole('link', { name: 'Sources' })).toHaveAttribute('aria-current', 'page');
    expect(within(header).getByRole('link', { name: 'Articles' })).toHaveAttribute('href', '/projects/p-1');
    expect(
      screen.getByText('Notes, documents, result files, or a draft you already wrote. Originals are kept unchanged and private to your account.'),
    ).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe(`${project().title} — sources · GroundScribe`));
  });

  it('offers to open the editor, says processing needs no model, and does not offer a draft that cannot be made yet', async () => {
    sourcesBackend([NOTES]);
    await openSources();

    expect(await screen.findByRole('link', { name: 'Open editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(screen.getByText('Processing continues in the background and needs no model. You can start writing now.')).toBeInTheDocument();
    expect(screen.queryByText('Request an initial draft')).not.toBeInTheDocument();
  });

  describe('where the page leads on to', () => {
    const TWO = { articles: [articleSummary({ id: 'a-1', title: 'Notes on a failed retrieval eval' }), articleSummary({ id: 'a-2', title: 'A second look' })] };

    it('is the project\'s page when the project has several articles and the writer came from none of them', async () => {
      sourcesBackend([NOTES], { '/projects/p-1/articles': TWO });
      await openSources();

      expect(await screen.findByRole('link', { name: 'Open the project' })).toHaveAttribute('href', '/projects/p-1');
      expect(screen.queryByRole('link', { name: 'Open editor' })).not.toBeInTheDocument();
      expect(screen.queryByRole('link', { name: 'Back to editor' })).not.toBeInTheDocument();
    });

    it('is the editor of the article the writer came from, which the header leads back to as well', async () => {
      rememberArticle({ projectId: 'p-1', articleId: 'a-2' });
      sourcesBackend([NOTES], { '/projects/p-1/articles': TWO });
      await openSources();

      expect(await screen.findByRole('link', { name: 'Open editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-2/editor');
      expect(screen.getByRole('link', { name: 'Back to editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-2/editor');
    });

    it('is the project\'s page when the project has no article', async () => {
      sourcesBackend([NOTES], { '/projects/p-1/articles': { articles: [] } });
      await openSources();

      expect(await screen.findByRole('link', { name: 'Open the project' })).toHaveAttribute('href', '/projects/p-1');
    });
  });

  it('shows only the drop target and the lead for a project with no sources', async () => {
    sourcesBackend([]);
    await openSources();

    expect(screen.getByText('Drop files here')).toBeInTheDocument();
    expect(screen.getByText('Markdown, text, PDF, Word, CSV. Other types are stored and can be cited by hand.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Choose files' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Paste text' })).toBeInTheDocument();
    // Nothing is loading, and the live region that will say how a run of files came out has nothing to say yet.
    await waitFor(() => expect(screen.getByRole('status')).toBeEmptyDOMElement());
    expect(screen.queryByRole('list', { name: 'Sources' })).not.toBeInTheDocument();
    expect(screen.queryByText(/No sources/)).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Open editor' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Text of the selected source')).not.toBeInTheDocument();
  });

  it('says the page does not exist for a project that is not there', async () => {
    sourcesBackend([], { '/projects/p-1': () => refusal(404, 'No such project.') });
    openApp('/projects/p-1/sources');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('says why the list could not be loaded and loads it again on request', async () => {
    let up = false;
    sourcesBackend([], { '/projects/p-1/sources': () => (up ? [NOTES] : refusal(500, 'Internal Server Error')) });
    await openSources();

    expect(await screen.findByText('Internal Server Error')).toBeInTheDocument();
    up = true;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('button', { name: 'eval-run-notes.md' })).toBeInTheDocument();
  });
});

describe('a source and how reading it went', () => {
  it('shows a file that is being read with a spinner and its name', async () => {
    fakeEventSource();
    sourcesBackend([readingSource('s-3', 'design-doc-v3.pdf')]);
    await openSources();

    const row = within(await screen.findByRole('button', { name: 'design-doc-v3.pdf' }).then((button) => button.closest('li') as HTMLElement));
    expect(row.getByRole('status')).toHaveTextContent('Reading…');
    expect(row.getByText('Source')).toBeInTheDocument();
  });

  it.each([
    ['line', 'Ready, addressable by line'],
    ['page', 'Ready, addressable by page'],
    ['paragraph', 'Ready, addressable by paragraph'],
    ['row', 'Ready, addressable by row'],
  ] as const)('says a %s file is "%s", with the number of passages', async (kind, text) => {
    sourcesBackend([source({ revision: sourceRevision({ locator_kind: kind, segment_count: 12 }) })]);
    await openSources();

    const row = within(await screen.findByRole('button', { name: 'eval-run-notes.md' }).then((button) => button.closest('li') as HTMLElement));
    expect(row.getByText(text)).toBeInTheDocument();
    expect(row.getByText('12 passages')).toBeInTheDocument();
  });

  it('says a file that has no text is not readable, and why', async () => {
    sourcesBackend([
      source({
        id: 's-4',
        name: 'whiteboard-photo.png',
        revision: sourceRevision({ status: 'unreadable', status_detail: 'Images are kept but not read.', segment_count: 0 }),
      }),
    ]);
    await openSources();

    const row = within(await screen.findByRole('button', { name: 'whiteboard-photo.png' }).then((button) => button.closest('li') as HTMLElement));
    expect(row.getByText('Not readable')).toBeInTheDocument();
    expect(row.getByText('Images are kept but not read.')).toBeInTheDocument();
    expect(row.getByRole('button', { name: 'Replace file for whiteboard-photo.png' })).toBeInTheDocument();
    expect(row.queryByRole('button', { name: /^Retry/ })).not.toBeInTheDocument();
  });

  it('says a file the reader broke on could not be processed, and offers to retry it', async () => {
    sourcesBackend([
      source({ id: 's-5', name: 'old-draft.docx', revision: sourceRevision({ status: 'failed', status_detail: 'It could not be processed.' }) }),
    ]);
    await openSources();

    const row = within(await screen.findByRole('button', { name: 'old-draft.docx' }).then((button) => button.closest('li') as HTMLElement));
    expect(row.getByText('Could not be processed')).toBeInTheDocument();
    expect(row.getByRole('button', { name: 'Retry old-draft.docx' })).toBeInTheDocument();
  });

  it('opens the file picker from Replace file on a file that cannot be read', async () => {
    const open = vi.spyOn(HTMLInputElement.prototype, 'click');
    sourcesBackend([source({ id: 's-4', name: 'whiteboard-photo.png', revision: sourceRevision({ status: 'unreadable' }) })]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: 'Replace file for whiteboard-photo.png' }));

    expect(open).toHaveBeenCalledTimes(1);
    expect(pickerIn(rowOf('whiteboard-photo.png'))).toBeInTheDocument();
    open.mockRestore();
  });

  it('offers no retry for a file that was read', async () => {
    sourcesBackend([NOTES]);
    await openSources();

    expect(await screen.findByRole('button', { name: 'eval-run-notes.md' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Retry/ })).not.toBeInTheDocument();
  });

  it('shows what the server left out of a file it read in part, under the row', async () => {
    sourcesBackend([source({ revision: sourceRevision({ status_detail: 'Only the first 20,000 rows were read.' }) })]);
    await openSources();

    const row = within(await screen.findByRole('button', { name: 'eval-run-notes.md' }).then((button) => button.closest('li') as HTMLElement));
    expect(row.getByText('Only the first 20,000 rows were read.')).toBeInTheDocument();
    expect(row.getByText(/Ready, addressable/)).toBeInTheDocument();
  });

  it('says an existing draft is not used as evidence', async () => {
    sourcesBackend([source({ id: 's-6', name: 'old-draft.docx', role: 'draft' })]);
    await openSources();

    expect(await screen.findByText('Existing draft. Not used as evidence.')).toBeInTheDocument();
  });
});

describe('adding files', () => {
  it('uploads the files that were dropped one at a time, in order, each in the list at once', async () => {
    const uploads = heldUploads();
    sourcesBackend([], { '/projects/p-1/sources': uploads.route });
    await openSources();

    dropOnTarget(file('eval-run-notes.md'), file('retrieval-results.csv'));

    const list = await screen.findByRole('list', { name: 'Sources' });
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      expect.stringContaining('eval-run-notes.md'),
      expect.stringContaining('retrieval-results.csv'),
    ]);
    expect(within(list).getAllByText('Uploading…')).toHaveLength(2);
    await waitFor(() => expect(uploads.held).toHaveLength(1));
    expect(uploads.held.map((entry) => entry.name)).toEqual(['eval-run-notes.md']);

    await uploads.accept(0);
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    await uploads.accept(1);

    expect(uploads.held.map((entry) => entry.name)).toEqual(['eval-run-notes.md', 'retrieval-results.csv']);
    await waitFor(() => expect(screen.queryByText('Uploading…')).not.toBeInTheDocument());
    expect(screen.getAllByText('Ready, addressable by line')).toHaveLength(2);
  });

  it('shows the size of a file that is on its way', async () => {
    const uploads = heldUploads();
    sourcesBackend([], { '/projects/p-1/sources': uploads.route });
    await openSources();

    dropOnTarget(file('eval-run-notes.md', 'x'.repeat(1536)));

    expect(await screen.findByText('1.5 KB')).toBeInTheDocument();
  });

  it('uploads the files chosen in the picker', async () => {
    const uploads = heldUploads();
    sourcesBackend([], { '/projects/p-1/sources': uploads.route });
    await openSources();

    await userEvent.upload(pickerIn(screen.getByText('Drop files here').closest('.drop-zone') as HTMLElement), [
      file('eval-run-notes.md'),
      file('retrieval-results.csv'),
    ]);

    await waitFor(() => expect(uploads.held).toHaveLength(1));
    expect(await screen.findByText('retrieval-results.csv')).toBeInTheDocument();
  });

  it('opens the file picker from the Choose files button', async () => {
    sourcesBackend([]);
    await openSources();
    const input = pickerIn(screen.getByText('Drop files here').closest('.drop-zone') as HTMLElement);
    const opened = vi.spyOn(input, 'click');

    await userEvent.click(screen.getByRole('button', { name: 'Choose files' }));

    expect(opened).toHaveBeenCalled();
    expect(input).toHaveAttribute('tabindex', '-1');
  });

  it('says a file is too large in the server\'s words and still uploads the next one', async () => {
    const uploads = heldUploads();
    sourcesBackend([], { '/projects/p-1/sources': uploads.route });
    await openSources();

    dropOnTarget(file('design-doc-v3.pdf'), file('eval-run-notes.md'));
    await waitFor(() => expect(uploads.held).toHaveLength(1));
    await uploads.refuse(0, 413, 'Files up to 25 MB can be added.');
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    await uploads.accept(1);

    const refused = rowOf('design-doc-v3.pdf');
    expect(within(refused).getByRole('alert')).toHaveTextContent('Files up to 25 MB can be added.');
    expect(await screen.findByRole('button', { name: 'eval-run-notes.md' })).toBeInTheDocument();
    // Said once, when the whole run is over, and not for each file on its way.
    expect(screen.getAllByRole('status').map((status) => status.textContent)).toContain('Added 1 file. 1 could not be added.');
  });

  it('sends a refused file again on request and removes it on request', async () => {
    const uploads = heldUploads();
    sourcesBackend([], { '/projects/p-1/sources': uploads.route });
    await openSources();

    dropOnTarget(file('design-doc-v3.pdf'));
    await waitFor(() => expect(uploads.held).toHaveLength(1));
    await uploads.refuse(0, 409, 'A project holds at most 200 sources.');
    await userEvent.click(await screen.findByRole('button', { name: 'Try again with design-doc-v3.pdf' }));
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    await uploads.refuse(1, 409, 'A project holds at most 200 sources.');
    await userEvent.click(await screen.findByRole('button', { name: 'Remove design-doc-v3.pdf' }));

    expect(screen.queryByText('design-doc-v3.pdf')).not.toBeInTheDocument();
  });

  it('turns "Reading…" into "Ready" when the job reports that the text was read', async () => {
    const stream = fakeEventSource();
    const reading = readingSource('s-3', 'design-doc-v3.pdf', 'job-3');
    const read = source({ id: 's-3', name: 'design-doc-v3.pdf', revision: sourceRevision({ locator_kind: 'page', segment_count: 31 }) });
    sourcesBackend([reading], { '/projects/p-1/sources/s-3': detailOf(read) });
    await openSources();

    const row = within(rowOf('design-doc-v3.pdf'));
    const status = row.getByRole('status');
    expect(status).toHaveTextContent('design-doc-v3.pdf: Reading…');
    stream.emit({ event: 'job.status', data: { status: 'succeeded', terminal: true } });

    expect(await row.findByText('Ready, addressable by page')).toBeInTheDocument();
    // The same live region, so that what it turned into is said, with the name of the file it is about.
    expect(row.getByRole('status')).toBe(status);
    expect(status).toHaveTextContent('design-doc-v3.pdf: Ready, addressable by page');
    expect(row.getByText('31 passages')).toBeInTheDocument();
    expect(stream.url()).toMatch(/\/jobs\/job-3\/events$/);
  });

  it('uploads files that were handed over when the project was started, once', async () => {
    const uploads = heldUploads();
    sourcesBackend([], { '/projects/p-1/sources': uploads.route });
    stash('p-1', [file('eval-run-notes.md'), file('retrieval-results.csv')]);

    await openSources();

    await waitFor(() => expect(uploads.held).toHaveLength(1));
    expect(uploads.held[0]?.name).toBe('eval-run-notes.md');
    expect(await screen.findByText('retrieval-results.csv')).toBeInTheDocument();
    expect(take('p-1')).toEqual([]);
  });
});

describe('pasting text', () => {
  it('opens a dialog with a name, a text and the buttons Add and Cancel', async () => {
    sourcesBackend([]);
    await openSources();

    await userEvent.click(screen.getByRole('button', { name: 'Paste text' }));

    const dialog = screen.getByRole('dialog', { name: 'Paste text' });
    expect(within(dialog).getByLabelText('Name')).toHaveValue('Pasted notes');
    expect(within(dialog).getByLabelText('Text')).toHaveValue('');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('adds the pasted text as a source and closes the dialog', async () => {
    const backend = sourcesBackend([], {
      '/projects/p-1/sources/text': () => created(source({ id: 's-9', name: 'Run notes' })),
    });
    await openSources();

    await userEvent.click(screen.getByRole('button', { name: 'Paste text' }));
    const dialog = screen.getByRole('dialog');
    await userEvent.clear(within(dialog).getByLabelText('Name'));
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Run notes');
    await userEvent.click(within(dialog).getByLabelText('Text'));
    await userEvent.paste('Suite: retrieval-v2. 6 of 10 tests passed.');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }));

    expect(await screen.findByRole('button', { name: 'Run notes' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands.find((command) => command.path.endsWith('/text'))?.body).toMatchObject({
      name: 'Run notes',
      text: 'Suite: retrieval-v2. 6 of 10 tests passed.',
    });
  });

  it('asks for the text before sending anything', async () => {
    const backend = sourcesBackend([]);
    await openSources();

    await userEvent.click(screen.getByRole('button', { name: 'Paste text' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('Paste the text to add.')).toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('says the server\'s refusal at the field it names and keeps the dialog open', async () => {
    sourcesBackend([], {
      '/projects/p-1/sources/text': () =>
        refusal(422, [{ loc: ['body', 'name'], msg: 'The name is too long.', type: 'value_error' }]),
    });
    await openSources();

    await userEvent.click(screen.getByRole('button', { name: 'Paste text' }));
    const dialog = screen.getByRole('dialog');
    await userEvent.click(within(dialog).getByLabelText('Text'));
    await userEvent.paste('Four tests failed.');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }));

    expect(await within(dialog).findByText('The name is too long.')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Name')).toHaveAttribute('aria-invalid', 'true');
  });
});

describe('what can be done with a source', () => {
  const answer = (request: RecordedRequest, current: typeof NOTES) => ({ ...current, ...(request.body as object) });

  it('replaces the file with a new one as a revision of the same source', async () => {
    const backend = sourcesBackend([NOTES], {
      '/projects/p-1/sources/s-1/revisions': () => created({ ...NOTES, revision: sourceRevision({ ordinal: 2, status: 'processing', job_id: 'job-9' }) }),
      '/projects/p-1/sources/s-1': detailOf(NOTES),
    });
    fakeEventSource();
    await openSources();

    await userEvent.upload(pickerIn(rowOf('eval-run-notes.md')), file('eval-run-notes.md', 'changed'));

    await within(rowOf('eval-run-notes.md')).findByText('Reading…');
    expect(backend.commands.find((command) => command.path.endsWith('/revisions'))?.body).toMatchObject({
      file: { name: 'eval-run-notes.md' },
    });
  });

  it('retries reading a file the reader broke on', async () => {
    const unreadable = source({ id: 's-4', name: 'whiteboard-photo.png', revision: sourceRevision({ status: 'failed', status_detail: 'It could not be processed.' }) });
    const backend = sourcesBackend([unreadable], {
      '/projects/p-1/sources/s-4/retry': () => ({ ...unreadable, revision: sourceRevision({ status: 'processing', job_id: 'job-4' }) }),
    });
    fakeEventSource();
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: 'Retry whiteboard-photo.png' }));

    await within(rowOf('whiteboard-photo.png')).findByText('Reading…');
    expect(backend.commands.at(-1)).toMatchObject({ method: 'POST', path: '/projects/p-1/sources/s-4/retry' });
  });

  it('says the server\'s sentence under the row when a retry does not apply', async () => {
    const unreadable = source({ id: 's-4', name: 'whiteboard-photo.png', revision: sourceRevision({ status: 'failed', status_detail: 'It could not be processed.' }) });
    sourcesBackend([unreadable], { '/projects/p-1/sources/s-4/retry': () => refusal(409, 'This revision cannot be read again.') });
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: 'Retry whiteboard-photo.png' }));

    expect(await within(rowOf('whiteboard-photo.png')).findByRole('alert')).toHaveTextContent('This revision cannot be read again.');
  });

  it('links to the original of the current revision for download, from the menu', async () => {
    sourcesBackend([source({ revision: sourceRevision({ ordinal: 3 }) })]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: 'More actions for eval-run-notes.md' }));
    const link = screen.getByRole('menuitem', { name: 'Download original' });

    expect(link).toHaveAttribute('href', expect.stringMatching(/\/api\/projects\/p-1\/sources\/s-1\/revisions\/3\/original$/));
  });

  it('renames a source in place', async () => {
    let current = NOTES;
    const backend = sourcesBackend([NOTES], {
      '/projects/p-1/sources/s-1': (request: RecordedRequest) => (current = answer(request, current)),
    });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Rename');
    const field = screen.getByRole('textbox', { name: 'Name of eval-run-notes.md' });
    await userEvent.clear(field);
    await userEvent.type(field, 'eval-notes.md{Enter}');

    expect(await screen.findByRole('button', { name: 'eval-notes.md' })).toBeInTheDocument();
    expect(backend.commands.at(-1)).toMatchObject({ method: 'PATCH', body: { name: 'eval-notes.md' } });
  });

  it('hands the focus back to the name of the source when its renaming is given up with Escape or done', async () => {
    let current = NOTES;
    sourcesBackend([NOTES], { '/projects/p-1/sources/s-1': (request: RecordedRequest) => (current = answer(request, current)) });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Rename');
    await userEvent.keyboard('{Escape}');
    expect(screen.getByRole('button', { name: 'eval-run-notes.md' })).toHaveFocus();

    await chooseFromMenu('eval-run-notes.md', 'Rename');
    await userEvent.type(screen.getByRole('textbox', { name: 'Name of eval-run-notes.md' }), '{Enter}');
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Name of eval-run-notes.md' })).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'eval-run-notes.md' })).toHaveFocus();
  });

  it('turns a source into the existing draft and back', async () => {
    let current = NOTES;
    const backend = sourcesBackend([NOTES], {
      '/projects/p-1/sources/s-1': (request: RecordedRequest) => (current = answer(request, current)),
    });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Use as existing draft');
    const dialog = screen.getByRole('dialog', { name: 'Use as an existing draft?' });
    expect(dialog).toHaveAccessibleDescription('It will no longer count as evidence. Claims linked to it will need checking again.');
    expect(backend.commands).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Use as draft' }));
    expect(await screen.findByText('Existing draft. Not used as evidence.')).toBeInTheDocument();
    expect(backend.commands.at(-1)?.body).toEqual({ role: 'draft' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await chooseFromMenu('eval-run-notes.md', 'Use as source instead');
    expect(await screen.findByText('Source')).toBeInTheDocument();
    expect(backend.commands.at(-1)?.body).toEqual({ role: 'source' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('keeps a source a source when the writer cancels turning it into the existing draft', async () => {
    const backend = sourcesBackend([NOTES]);
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Use as existing draft');
    await userEvent.click(within(screen.getByRole('dialog', { name: 'Use as an existing draft?' })).getByRole('button', { name: 'Cancel' }));

    expect(backend.commands).toHaveLength(0);
    expect(screen.getByText('Source')).toBeInTheDocument();
  });

  it('says what the writer can still do with a source in one button and a menu, not a row of buttons', async () => {
    sourcesBackend([NOTES]);
    await openSources();

    const row = within(rowOf('eval-run-notes.md'));
    await row.findByRole('button', { name: 'More actions for eval-run-notes.md' });

    expect(row.getAllByRole('button').map((button) => button.textContent)).toEqual(['eval-run-notes.md', 'Read', '⋯']);
  });

  it('reads a source from its Read button', async () => {
    sourcesBackend([NOTES, RESULTS]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: 'Read retrieval-results.csv' }));

    expect(address()).toBe('/projects/p-1/sources?source=s-2');
  });

  it('brings the text to the reader, with a way back, when the viewer sits out of sight under the list', async () => {
    sourcesBackend([NOTES, RESULTS]);
    await openSources();
    const viewer = await screen.findByRole('complementary', { name: 'Text of the selected source' });
    vi.spyOn(viewer, 'getBoundingClientRect').mockReturnValue({ top: 2000, bottom: 2600 } as DOMRect);
    const scrolled = vi.fn();
    viewer.scrollIntoView = scrolled;

    await userEvent.click(screen.getByRole('button', { name: 'Read retrieval-results.csv' }));

    expect(scrolled).toHaveBeenCalledWith({ block: 'start' });
    expect(viewer).toHaveFocus();
    const heading = screen.getByRole('heading', { name: 'Sources' });
    heading.scrollIntoView = vi.fn();
    await userEvent.click(await screen.findByRole('button', { name: 'Back to the list' }));
    expect(heading).toHaveFocus();
  });

  it('leaves the page where it is when the viewer is beside the list', async () => {
    sourcesBackend([NOTES, RESULTS]);
    await openSources();
    const read = await screen.findByRole('button', { name: 'Read retrieval-results.csv' });
    const viewer = screen.getByRole('complementary', { name: 'Text of the selected source' });
    vi.spyOn(viewer, 'getBoundingClientRect').mockReturnValue({ top: 120, bottom: 700 } as DOMRect);

    await userEvent.click(read);

    expect(read).toHaveFocus();
    expect(screen.queryByRole('button', { name: 'Back to the list' })).toBeNull();
  });

  it('replaces a file from the menu through the same file picker', async () => {
    const backend = sourcesBackend([NOTES], {
      '/projects/p-1/sources/s-1/revisions': () => created({ ...NOTES, revision: sourceRevision({ ordinal: 2, status: 'processing', job_id: 'job-9', extracted_at: null }) }),
      '/projects/p-1/sources/s-1': detailOf(NOTES),
    });
    fakeEventSource();
    await openSources();
    const open = vi.spyOn(HTMLInputElement.prototype, 'click');

    await chooseFromMenu('eval-run-notes.md', 'Replace file');
    expect(open).toHaveBeenCalledTimes(1);
    await userEvent.upload(pickerIn(rowOf('eval-run-notes.md')), file('eval-run-notes.md', 'changed'));

    await within(rowOf('eval-run-notes.md')).findByText('Reading…');
    expect(backend.commands.find((command) => command.path.endsWith('/revisions'))).toBeDefined();
    open.mockRestore();
  });

  /** The source as the server answers for it: read for who uses it before it is removed, then deleted. */
  const removable = (used: { id: string; title: string }[] = []) => (request: RecordedRequest) =>
    request.method === 'DELETE' ? noContent() : { ...detailOf(NOTES), used_by: used };

  it('removes a source only after asking, and says what that deletes', async () => {
    const backend = sourcesBackend([NOTES, RESULTS], { '/projects/p-1/sources/s-1': removable() });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    const dialog = screen.getByRole('dialog', { name: 'Remove this source?' });
    await waitFor(() => expect(dialog).toHaveTextContent('The file and its earlier revisions are deleted from this project. No article is changed.'));
    expect(dialog).not.toHaveTextContent('Used by');
    expect(backend.commands).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove source' }));

    await waitFor(() => expect(screen.queryByRole('button', { name: 'eval-run-notes.md' })).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'retrieval-results.csv' })).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1/sources/s-1' });
  });

  it('names the articles that rest on a source before it is removed, and says what that does to them', async () => {
    const backend = sourcesBackend([NOTES], { '/projects/p-1/sources/s-1': removable([{ id: 'a-1', title: 'Chunk overlap' }, { id: 'a-2', title: 'Second look' }]) });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    const dialog = screen.getByRole('dialog', { name: 'Remove this source?' });
    await waitFor(() => expect(dialog).toHaveTextContent('Used by: Chunk overlap, Second look.'));
    expect(dialog).toHaveTextContent('their claims that relied on it will need rechecking');
    expect(dialog).toHaveTextContent('their tables copied from it will say the source is gone');
    expect(backend.commands).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove source' }));

    await waitFor(() => expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1/sources/s-1' }));
  });

  it('does not list the sources again to find out who uses one, and does not remove it before that is known', async () => {
    let answer: (detail: unknown) => void = () => undefined;
    const held = new Promise((resolve) => {
      answer = resolve;
    });
    const backend = sourcesBackend([NOTES], { '/projects/p-1/sources/s-1': (request: RecordedRequest) => (request.method === 'DELETE' ? noContent() : held) });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    const dialog = screen.getByRole('dialog', { name: 'Remove this source?' });
    expect(dialog).toHaveTextContent('Checking which articles use it…');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove source' }));
    expect(backend.commands).toHaveLength(0);

    answer({ ...detailOf(NOTES), used_by: [{ id: 'a-1', title: 'Chunk overlap' }] });
    await waitFor(() => expect(dialog).toHaveTextContent('Used by: Chunk overlap.'));
    expect(backend.requests.filter(({ path }) => path === '/projects/p-1/sources')).toHaveLength(1);
  });

  it('says that who uses a source could not be read, and keeps the source', async () => {
    const backend = sourcesBackend([NOTES], { '/projects/p-1/sources/s-1': () => refusal(500, 'Internal Server Error') });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    const dialog = screen.getByRole('dialog', { name: 'Remove this source?' });
    await waitFor(() => expect(dialog).toHaveTextContent('Which articles use it could not be read'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove source' }));

    expect(backend.commands).toHaveLength(0);
  });

  it('puts the focus on the heading of the page when the source that had it is removed, so that it is not lost', async () => {
    sourcesBackend([NOTES, RESULTS], { '/projects/p-1/sources/s-1': removable() });
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    const dialog = screen.getByRole('dialog');
    await waitFor(() => expect(dialog).toHaveTextContent('No article is changed.'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove source' }));

    await waitFor(() => expect(screen.queryByRole('button', { name: 'eval-run-notes.md' })).not.toBeInTheDocument());
    expect(screen.getByRole('heading', { name: 'Sources', level: 1 })).toHaveFocus();
  });

  it('gives the focus back to the menu button that opened the dialog when the removal is cancelled with Escape', async () => {
    sourcesBackend([NOTES]);
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    await userEvent.keyboard('{Escape}');

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'More actions for eval-run-notes.md' })).toHaveFocus();
  });

  it('keeps the source when the removal is cancelled', async () => {
    const backend = sourcesBackend([NOTES]);
    await openSources();

    await chooseFromMenu('eval-run-notes.md', 'Remove');
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }));

    expect(screen.getByRole('button', { name: 'eval-run-notes.md' })).toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('selects a source by clicking its name and keeps the choice in the address', async () => {
    sourcesBackend([NOTES, RESULTS]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: 'retrieval-results.csv' }));

    expect(address()).toBe('/projects/p-1/sources?source=s-2');
    expect(screen.getByRole('button', { name: 'retrieval-results.csv' })).toHaveAttribute('aria-current', 'true');
    expect(inList().getAllByRole('listitem')).toHaveLength(2);
  });
});
