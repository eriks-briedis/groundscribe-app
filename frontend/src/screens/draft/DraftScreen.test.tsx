import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { DraftState } from '@/api/draft';
import type { Source } from '@/api/sources';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { fakeEventSource, noConnection, refusal, type RecordedRequest } from '@/test/backend';
import { brief, draftState, finishedDraft, NO_DRAFT } from '@/test/draft';
import { OPENED } from '@/test/editorScreen';
import { articleSummary, project } from '@/test/projects';
import { created, heldUploads, readingSource, source, sourceRevision } from '@/test/sources';
import { dragOf } from '@/test/sourcesScreen';


const NOTES = source({ id: 's-1', name: 'eval-run-notes.md' });
const RESULTS = source({ id: 's-2', name: 'retrieval-results.csv' });
const OLD_DRAFT = source({ id: 's-3', name: 'old-draft.docx', role: 'draft' });
const STARTED = () => new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202 });
const KEY = 'groundscribe:brief:a-1';

interface Server {
  state: DraftState;
  sources: Source[];
  post: (request: RecordedRequest) => unknown;
  /** Routes that replace or add to these. */
  extra: Parameters<typeof backendFor>[1];
}

/** A project with one article, whose drafts and sources the test can change as it goes. */
function server(overrides: Partial<Server> = {}) {
  const state: Server = { state: NO_DRAFT, sources: [NOTES], post: STARTED, extra: {}, ...overrides };
  const backend = backendFor(WRITER, {
    '/projects/p-1': project(),
    '/projects/p-1/articles': { articles: [articleSummary()] },
    '/projects/p-1/articles/a-1/document': OPENED,
    '/projects/p-1/sources': () => state.sources,
    '/projects/p-1/articles/a-1/draft': (request: RecordedRequest) => (request.method === 'GET' ? state.state : state.post(request)),
    ...state.extra,
  });
  return { state, backend };
}

const posts = (backend: ReturnType<typeof server>['backend']) => backend.commands.filter((command) => command.method === 'POST' && command.path === '/projects/p-1/articles/a-1/draft');

async function openBrief() {
  openApp('/projects/p-1/articles/a-1/draft');
  await screen.findByRole('textbox', { name: 'What should the article say?' });
}

const pointers = () => screen.getByRole('textbox', { name: 'What should the article say?' });
const generate = () => screen.getByRole('button', { name: /Generate draft|Try again in/ });
const sourceBox = (name: string) => screen.getByRole('checkbox', { name });

/** Writes the pointers and presses Generate draft. */
async function send(text = 'The pass rate hid the failure.') {
  await userEvent.type(pointers(), text);
  await userEvent.click(generate());
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('the page', () => {
  it('asks the questions of the brief in the words of the design, with the length at medium', async () => {
    server();
    await openBrief();

    expect(screen.getByRole('heading', { name: 'Draft from your sources' })).toBeInTheDocument();
    expect(pointers()).toHaveAttribute('rows', '5');
    expect(pointers()).toHaveAttribute('placeholder', 'The points to make, in any order. Rough notes are fine.');
    expect(pointers()).toHaveFocus();
    expect(screen.getByRole('textbox', { name: 'Your own reactions and experiences (optional)' })).toHaveAttribute('rows', '3');
    expect(screen.getByText('Written as your view, not as a finding from the sources.')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Intended reader (optional)' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Voice guidance (optional)' })).toHaveAttribute('rows', '2');
    const length = screen.getByRole('group', { name: 'Approximate length' });
    expect(within(length).getAllByRole('radio').map((radio) => radio.parentElement?.textContent)).toEqual([
      'Short, up to 600 words',
      'Medium, up to 1,200 words',
      'Long, up to 2,000 words',
    ]);
    expect(screen.getByRole('radio', { name: 'Medium, up to 1,200 words' })).toBeChecked();
    expect(screen.getByText('Sends this brief and the selected sources to your model connection.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to the editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(screen.getByText('Where the sources are silent')).toBeInTheDocument();
    expect(screen.getByText('The draft leaves the point out or inserts a visible TODO. It does not invent facts, numbers, experiences or sources.')).toBeInTheDocument();
  });

  it('sits in the project frame, with Sources and Editor in the header', async () => {
    server();
    await openBrief();

    const header = screen.getAllByRole('banner')[0] as HTMLElement;
    expect(within(header).getByRole('link', { name: 'Sources' })).toHaveAttribute('href', '/projects/p-1/sources');
    expect(within(header).getByRole('link', { name: 'Editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    await waitFor(() => expect(document.title).toBe(`${OPENED.article.title} — draft · GroundScribe`));
  });

  it('tells an unknown article from a known one', async () => {
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': () => refusal(404, 'No such article.'), '/projects/p-1/articles/a-1/draft': NO_DRAFT });
    openApp('/projects/p-1/articles/a-1/draft');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });
});

describe('the brief that was sent before', () => {
  const LAST = finishedDraft({
    brief: brief({ pointers: 'Overlap helps.', notes: 'I doubted it.', reader: 'Engineers', length: 'long', voice: 'Plain', source_ids: ['s-1'] }),
  });

  it('fills the fields from it', async () => {
    server({ state: draftState({ last: LAST }), sources: [NOTES, RESULTS] });
    await openBrief();

    expect(pointers()).toHaveValue('Overlap helps.');
    expect(screen.getByRole('textbox', { name: 'Your own reactions and experiences (optional)' })).toHaveValue('I doubted it.');
    expect(screen.getByRole('textbox', { name: 'Intended reader (optional)' })).toHaveValue('Engineers');
    expect(screen.getByRole('textbox', { name: 'Voice guidance (optional)' })).toHaveValue('Plain');
    expect(screen.getByRole('radio', { name: 'Long, up to 2,000 words' })).toBeChecked();
  });

  it('checks the sources it named that still exist and are ready, and none that were added since', async () => {
    server({ state: draftState({ last: LAST }), sources: [NOTES, RESULTS] });
    await openBrief();

    await waitFor(() => expect(sourceBox('retrieval-results.csv')).not.toBeChecked());
    expect(sourceBox('eval-run-notes.md')).toBeChecked();
  });

  it('keeps what is typed for this tab and prefers it to the last brief', async () => {
    server({ state: draftState({ last: LAST }) });
    const { unmount } = openApp('/projects/p-1/articles/a-1/draft');
    await screen.findByRole('textbox', { name: 'What should the article say?' });

    await userEvent.clear(pointers());
    await userEvent.type(pointers(), 'New points.');
    expect(JSON.parse(sessionStorage.getItem(KEY) ?? 'null')).toMatchObject({ pointers: 'New points.', length: 'long' });
    unmount();

    await openBrief();
    expect(pointers()).toHaveValue('New points.');
  });

  it('ignores a kept brief it cannot read', async () => {
    sessionStorage.setItem(KEY, '{"pointers": 3}');
    server({ state: draftState({ last: LAST }) });
    await openBrief();

    expect(pointers()).toHaveValue('Overlap helps.');
  });
});

describe('the sources', () => {
  it('checks every source that was read, and lists writing examples apart as sources for voice', async () => {
    server({ sources: [NOTES, RESULTS, OLD_DRAFT] });
    await openBrief();

    await screen.findByRole('checkbox', { name: 'eval-run-notes.md' });
    for (const name of ['eval-run-notes.md', 'retrieval-results.csv', 'old-draft.docx']) expect(sourceBox(name)).toBeChecked();
    const examples = screen.getByRole('group', { name: 'Writing examples' });
    expect(within(examples).getByText('Used for voice, not as evidence.')).toBeInTheDocument();
    expect(within(examples).getByRole('checkbox', { name: 'old-draft.docx' })).toBeInTheDocument();
    expect(within(examples).queryByRole('checkbox', { name: 'eval-run-notes.md' })).not.toBeInTheDocument();
  });

  it('shows a source that is still being read, and one that could not be read, as unavailable and says why', async () => {
    fakeEventSource();
    server({
      sources: [
        NOTES,
        readingSource('s-4', 'design-doc-v3.pdf'),
        source({ id: 's-5', name: 'whiteboard-photo.png', revision: sourceRevision({ status: 'unreadable' }) }),
        source({ id: 's-6', name: 'broken.docx', revision: sourceRevision({ status: 'failed' }) }),
      ],
    });
    await openBrief();

    const reading = await screen.findByRole('checkbox', { name: 'design-doc-v3.pdf' });
    expect(reading).toBeDisabled();
    expect(reading).not.toBeChecked();
    expect(reading).toHaveAccessibleDescription('Still being read. Available when it finishes.');
    for (const name of ['whiteboard-photo.png', 'broken.docx']) {
      expect(sourceBox(name)).toBeDisabled();
      expect(sourceBox(name)).toHaveAccessibleDescription('Could not be read.');
    }
  });

  it('says what a draft with no sources is, and still offers to add some', async () => {
    server({ sources: [] });
    await openBrief();

    expect(
      await screen.findByText('No sources yet. The draft is written from your pointers alone, with a visible TODO wherever a fact is needed.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add sources' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Paste text' })).toBeInTheDocument();
  });

  it('checks a source that was being read when it has been read', async () => {
    fakeEventSource();
    const { state } = server({ sources: [NOTES, readingSource('s-4', 'design-doc-v3.pdf')] });
    await openBrief();
    await screen.findByRole('checkbox', { name: 'design-doc-v3.pdf' });

    state.sources = [NOTES, source({ id: 's-4', name: 'design-doc-v3.pdf' })];
    await act(async () => void (await vi.advanceTimersByTimeAsync(5000)));

    await waitFor(() => expect(sourceBox('design-doc-v3.pdf')).toBeChecked());
    expect(sourceBox('design-doc-v3.pdf')).toBeEnabled();
  });

  it('adds pasted text as a source that is checked at once', async () => {
    server({ sources: [NOTES], extra: { '/projects/p-1/sources/text': () => created(source({ id: 's-9', name: 'Pasted notes' })) } });
    await openBrief();
    await screen.findByRole('checkbox', { name: 'eval-run-notes.md' });

    await userEvent.click(screen.getByRole('button', { name: 'Paste text' }));
    const dialog = screen.getByRole('dialog', { name: 'Paste text' });
    await userEvent.click(within(dialog).getByRole('textbox', { name: 'Text' }));
    await userEvent.paste('Suite: retrieval-v2. 6 of 10 tests passed.');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }));

    expect(await screen.findByRole('checkbox', { name: 'Pasted notes' })).toBeChecked();
  });

  it('adds files dropped anywhere on the page', async () => {
    // The fake backend reads an uploaded file through the platform, which waits on timers a fake clock holds back.
    vi.useRealTimers();
    const uploads = heldUploads();
    server({ extra: { '/projects/p-1/sources': uploads.route } });
    await openBrief();

    fireEvent.drop(window, dragOf(new File(['text'], 'notes.md')));

    await waitFor(() => expect(uploads.held).toHaveLength(1), { timeout: 5000 });
    expect(uploads.held[0]?.name).toBe('notes.md');
    expect(await screen.findByText('notes.md')).toBeInTheDocument();
  });
});

describe('what is sent', () => {
  it('sends the fields as they were typed, empty ones as null, and no source choice while every source is checked', async () => {
    const { backend } = server({ sources: [NOTES, RESULTS] });
    await openBrief();
    await screen.findByRole('checkbox', { name: 'eval-run-notes.md' });

    await userEvent.type(screen.getByRole('textbox', { name: 'Intended reader (optional)' }), 'Engineers');
    await userEvent.click(screen.getByRole('radio', { name: 'Short, up to 600 words' }));
    await send('  Overlap helps.  ');

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toEqual({
      pointers: 'Overlap helps.',
      notes: null,
      reader: 'Engineers',
      length: 'short',
      voice: null,
      source_ids: null,
    });
  });

  it('sends the sources that are checked when some are not', async () => {
    const { backend } = server({ sources: [NOTES, RESULTS] });
    await openBrief();
    await userEvent.click(await screen.findByRole('checkbox', { name: 'retrieval-results.csv' }));
    await send();

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toMatchObject({ source_ids: ['s-1'] });
  });

  it('sends an empty choice when every source is unchecked, which is not the same as no choice', async () => {
    const { backend } = server({ sources: [NOTES] });
    await openBrief();
    await userEvent.click(await screen.findByRole('checkbox', { name: 'eval-run-notes.md' }));
    await send();

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toMatchObject({ source_ids: [] });
  });

  it('sends the sources a brief of an earlier visit named', async () => {
    const { backend } = server({
      state: draftState({ last: finishedDraft({ brief: brief({ source_ids: ['s-2'] }) }) }),
      sources: [NOTES, RESULTS],
    });
    await openBrief();
    await waitFor(() => expect(sourceBox('eval-run-notes.md')).not.toBeChecked());
    await userEvent.click(generate());

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toMatchObject({ source_ids: ['s-2'] });
  });

  it('sends a draft with no sources and nothing else asked of the writer', async () => {
    const { backend } = server({ sources: [] });
    await openBrief();
    await send();

    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    expect(posts(backend)[0]?.body).toMatchObject({ source_ids: null });
  });
});

describe('when the draft has started', () => {
  it('goes to the editor in place of the brief, forgets the brief it kept, and sends once', async () => {
    const { backend } = server();
    await openBrief();
    const entries = window.history.length;
    await send();

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
    expect(window.history.length).toBe(entries);
    expect(sessionStorage.getItem(KEY)).toBeNull();
    expect(posts(backend)).toHaveLength(1);
  });

  it('says it is being sent, and does not send twice while the request is out', async () => {
    let answer: (response: Response) => void = () => undefined;
    const { backend } = server({ post: () => new Promise<Response>((resolve) => (answer = resolve)) });
    await openBrief();
    await send();

    expect(generate()).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(generate());
    expect(posts(backend)).toHaveLength(1);
    await act(async () => answer(STARTED()));
    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
  });
});

describe('when the writer has gone elsewhere while the brief was on its way', () => {
  it('leaves them where they went', async () => {
    let answer: (response: Response) => void = () => undefined;
    server({ post: () => new Promise<Response>((resolve) => (answer = resolve)) });
    await openBrief();
    await send();

    act(() => window.history.pushState(null, '', '/projects/p-1/sources'));
    await act(async () => answer(STARTED()));

    expect(window.location.pathname).toBe('/projects/p-1/sources');
  });
});

describe('when the server will not take it', () => {
  it('says its sentence beside the pointers and keeps what was typed', async () => {
    server({ post: () => new Response(JSON.stringify({ detail: 'Say what the article should say.', field: 'pointers' }), { status: 422 }) });
    await openBrief();
    await userEvent.click(generate());

    expect(await screen.findByText('Say what the article should say.')).toBeInTheDocument();
    expect(pointers()).toHaveAttribute('aria-invalid', 'true');
    expect(pointers()).toHaveAccessibleDescription('Say what the article should say.');
    expect(pointers()).toHaveFocus();
    expect(generate()).not.toHaveAttribute('aria-disabled', 'true');
  });

  it('says its sentence at the sources when it is about the choice of sources', async () => {
    server({
      sources: [NOTES],
      post: () => new Response(JSON.stringify({ detail: 'One of the sources is not in this project.', field: 'source_ids' }), { status: 422 }),
    });
    await openBrief();
    await send();

    const problem = await screen.findByText('One of the sources is not in this project.');
    expect(problem).toHaveAttribute('role', 'alert');
    expect(screen.getByRole('group', { name: 'Sources to draw on' })).toContainElement(problem);
  });

  it('says a draft needs a model connection, with the way to add one', async () => {
    server({ post: () => noConnection('No model connection.') });
    await openBrief();
    await send();

    expect(await screen.findByText(/Drafting needs a model connection\./)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Add one in Settings' })).toHaveAttribute('href', '/settings/model');
    expect(address()).toBe('/projects/p-1/articles/a-1/draft');
  });

  it('counts down to when drafts may be asked for again, on the button', async () => {
    const { backend } = server({ post: () => refusal(429, 'Too many drafts.', { 'Retry-After': '3' }) });
    await openBrief();
    await send();

    const button = await screen.findByRole('button', { name: 'Try again in 3s' });
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByText('Too many drafts.')).toHaveAttribute('role', 'status');
    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(screen.getByRole('button', { name: 'Try again in 2s' })).toBeInTheDocument();
    await act(async () => void (await vi.advanceTimersByTimeAsync(2000)));
    expect(generate()).toHaveTextContent('Generate draft');
    expect(generate()).not.toHaveAttribute('aria-disabled', 'true');
    expect(posts(backend)).toHaveLength(1);
  });

  it('says what the server said when a review of the article is being written, and stays on the brief', async () => {
    server({ post: () => refusal(409, 'Something is still being written for this article. Wait for it or stop it.') });
    await openBrief();
    await send();

    expect(await screen.findByRole('alert')).toHaveTextContent('Something is still being written for this article. Wait for it or stop it.');
    expect(address()).toBe('/projects/p-1/articles/a-1/draft');
  });

  it('shows any other refusal above the buttons', async () => {
    server({ post: () => refusal(500, 'The server broke.') });
    await openBrief();
    await send();

    expect(await screen.findByRole('alert')).toHaveTextContent('The server broke.');
  });
});

describe('when a draft is already being written', () => {
  it('says so, leads to the editor, and does not offer another', async () => {
    const { backend } = server({ state: draftState({ running_job_id: 'job-9' }) });
    await openBrief();

    expect(screen.getByText('A draft is being written.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to the editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(generate()).toBeDisabled();
    expect(posts(backend)).toHaveLength(0);
  });
});

describe('when the draft state cannot be read', () => {
  it('says so and tries again on request', async () => {
    let up = false;
    backendFor(WRITER, {
      '/projects/p-1/articles/a-1/document': OPENED,
      '/projects/p-1/sources': [],
      '/projects/p-1/articles/a-1/draft': () => (up ? NO_DRAFT : refusal(500, 'Broken.')),
    });
    openApp('/projects/p-1/articles/a-1/draft');
    await screen.findByText('The draft brief could not be opened.');
    up = true;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('textbox', { name: 'What should the article say?' })).toBeInTheDocument();
  });
});
