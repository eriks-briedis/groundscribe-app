import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { address } from '@/test/app';
import type { RecordedRequest } from '@/test/backend';
import { OPENED, savedAs } from '@/test/editorScreen';
import { articleOut, articleSummary } from '@/test/projects';
import { detailOf, pagedSegments, source } from '@/test/sources';
import { openSources, sourcesBackend } from '@/test/sourcesScreen';
import { pagedTable, RESULTS, sourceRows, sourceTable } from '@/test/tables';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => vi.unstubAllGlobals());

const DRAFT = source({ id: 's-6', name: 'old-draft.docx', role: 'draft' });
const RESULTS_CSV = source({ id: 's-1', name: 'results.csv', media_type: 'text/csv' });
const TABLE = sourceTable({ label: 'results.csv' });
const DRAFT_TEXT = '# Chunk overlap\n\nOverlap helps multi-hop questions.';
const OPEN = 'Open old-draft.docx in the editor as an article';

const FIRST = articleSummary({ id: 'a-1', title: 'Chunk overlap, a first look' });
const SECOND = articleSummary({ id: 'a-2', title: 'Second look' });
const MADE = articleOut({ id: 'a-3', title: 'Chunk overlap' });

/** The server for a project whose articles are `listed`, with a draft and a results table among its sources. */
function projectOf(listed: ReturnType<typeof articleSummary>[], making: () => Response | Promise<Response> = () => new Response(JSON.stringify(MADE), { status: 201 })) {
  return sourcesBackend([DRAFT, RESULTS_CSV], {
    '/projects/p-1/articles': (request: RecordedRequest) => (request.method === 'POST' ? making() : { articles: listed }),
    '/projects/p-1/articles/a-1/document': (request: RecordedRequest) => (request.method === 'GET' ? OPENED : savedAs('etag-1', 4)),
    '/projects/p-1/articles/a-2/document': (request: RecordedRequest) =>
      request.method === 'GET' ? { ...OPENED, article: articleOut({ id: 'a-2' }), etag: 'etag-second' } : savedAs('etag-1', 4),
    '/projects/p-1/sources/s-6': detailOf(DRAFT),
    '/projects/p-1/sources/s-6/revisions/1/segments': pagedSegments([]),
    '/projects/p-1/sources/s-6/revisions/1/text': { text: DRAFT_TEXT, locator_kind: 'paragraph', char_count: DRAFT_TEXT.length },
    '/projects/p-1/sources/s-1': detailOf(RESULTS_CSV),
    '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments([]),
    '/projects/p-1/sources/s-1/tables': { tables: [TABLE] },
    '/projects/p-1/sources/s-1/tables/0': pagedTable(TABLE, sourceRows(...RESULTS)),
  });
}

type Backend = ReturnType<typeof projectOf>;

const commandsOn = (backend: Backend, method: string, path: string) => backend.commands.filter((command) => command.method === method && command.path === path);
const question = () => screen.queryByRole('dialog', { name: 'Which article?' });
const viewer = () => within(screen.getByLabelText('Text of the selected source'));

/** Presses "Insert table" in the dialog of the table of `results.csv`. */
async function insertTable() {
  await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
  const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
  await within(dialog).findByText('The table has 4 rows and 5 columns.');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));
}

describe('an article with a draft the writer brought', () => {
  it('goes to the only article of the project without asking', async () => {
    const backend = projectOf([FIRST]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    expect(question()).not.toBeInTheDocument();
    expect(await screen.findByRole('dialog', { name: 'Replace “Chunk overlap, a first look” with this draft?' })).toBeInTheDocument();
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-1/document')).toHaveLength(0);
  });

  it('asks which article when the project has several, and lists them with a new one last', async () => {
    projectOf([FIRST, SECOND]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    const dialog = await screen.findByRole('dialog', { name: 'Which article?' });
    expect(within(dialog).getAllByRole('button').map((button) => button.textContent)).toEqual(['Chunk overlap, a first look', 'Second look', 'New article']);
  });

  it('tells articles of one title apart by when they were changed', async () => {
    projectOf([articleSummary({ id: 'a-1', title: 'Untitled', updated_at: '2026-03-01T10:00:00Z' }), articleSummary({ id: 'a-2', title: 'Untitled', updated_at: '2026-03-02T09:30:00Z' })]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    const dialog = await screen.findByRole('dialog', { name: 'Which article?' });
    const names = within(dialog).getAllByRole('button').map((button) => button.textContent);
    expect(names[0]).toMatch(/^Untitled · changed /);
    expect(names[0]).not.toBe(names[1]);
  });

  it('replaces the article that was chosen, and opens its editor', async () => {
    const backend = projectOf([FIRST, SECOND]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Which article?' })).getByRole('button', { name: 'Second look' }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Replace the article' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-2/editor'));
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-2/document')[0]?.body).toMatchObject({ base_etag: 'etag-second', checkpoint: true });
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-1/document')).toHaveLength(0);
  });

  it('becomes a new article in one call when the writer chooses a new one', async () => {
    const backend = projectOf([FIRST, SECOND]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Which article?' })).getByRole('button', { name: 'New article' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-3/editor'));
    const [made] = commandsOn(backend, 'POST', '/projects/p-1/articles');
    expect(JSON.stringify(made?.body)).toContain('Overlap helps multi-hop questions.');
    expect(backend.commands).toHaveLength(1);
  });

  it('becomes a new article without asking when the project has none', async () => {
    const backend = projectOf([]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-3/editor'));
    expect(question()).not.toBeInTheDocument();
    expect(commandsOn(backend, 'POST', '/projects/p-1/articles')).toHaveLength(1);
  });

  it('offers a new article instead when the only article has text, and makes one of the draft', async () => {
    const backend = projectOf([FIRST]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await userEvent.click(within(await screen.findByRole('dialog', { name: /^Replace/ })).getByRole('button', { name: 'New article instead' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-3/editor'));
    expect(JSON.stringify(commandsOn(backend, 'POST', '/projects/p-1/articles')[0]?.body)).toContain('Overlap helps multi-hop questions.');
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-1/document')).toHaveLength(0);
  });

  it('makes one article however often the button is pressed while it is being made, and says it is opening', async () => {
    let finish: (response: Response) => void = () => undefined;
    const held = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    const backend = projectOf([], () => held);
    await openSources();
    const user = userEvent.setup();

    const button = await screen.findByRole('button', { name: OPEN });
    await user.click(button);
    await user.click(button);

    await waitFor(() => expect(button).toHaveTextContent('Opening…'));
    finish(new Response(JSON.stringify(MADE), { status: 201 }));
    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-3/editor'));
    expect(commandsOn(backend, 'POST', '/projects/p-1/articles')).toHaveLength(1);
  });

  it('does nothing when the writer gives up on the question', async () => {
    const backend = projectOf([FIRST, SECOND]);
    await openSources();

    await userEvent.click(await screen.findByRole('button', { name: OPEN }));
    await screen.findByRole('dialog', { name: 'Which article?' });
    await userEvent.keyboard('{Escape}');

    await waitFor(() => expect(question()).not.toBeInTheDocument());
    expect(backend.commands).toHaveLength(0);
    expect(address()).toBe('/projects/p-1/sources');
  });
});

describe('a table made from a source', () => {
  it('goes to the only article without asking', async () => {
    const backend = projectOf([FIRST]);
    const pushed = vi.spyOn(window.history, 'pushState');
    await openSources('?source=s-1');

    await insertTable();

    await waitFor(() => expect(pushed).toHaveBeenCalledWith(null, '', expect.stringMatching(/^\/projects\/p-1\/articles\/a-1\/editor\?table=/)));
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-1/document')).toHaveLength(1);
    expect(question()).not.toBeInTheDocument();
  });

  it('asks which article when the project has several, before the table is chosen, and puts it in the one picked', async () => {
    const backend = projectOf([FIRST, SECOND]);
    const pushed = vi.spyOn(window.history, 'pushState');
    await openSources('?source=s-1');

    await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
    expect(screen.queryByRole('dialog', { name: 'Table from a source' })).not.toBeInTheDocument();
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Which article?' })).getByRole('button', { name: 'Second look' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    await waitFor(() => expect(pushed).toHaveBeenCalledWith(null, '', expect.stringMatching(/^\/projects\/p-1\/articles\/a-2\/editor\?table=/)));
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-2/document')).toHaveLength(1);
    expect(commandsOn(backend, 'PUT', '/projects/p-1/articles/a-1/document')).toHaveLength(0);
  });

  it('starts a new article with the table when the writer chooses one, or when the project has none', async () => {
    const backend = projectOf([FIRST, SECOND]);
    const pushed = vi.spyOn(window.history, 'pushState');
    await openSources('?source=s-1');

    await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Which article?' })).getByRole('button', { name: 'New article' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    await waitFor(() => expect(pushed).toHaveBeenCalledWith(null, '', expect.stringMatching(/^\/projects\/p-1\/articles\/a-3\/editor\?table=/)));
    const [made] = commandsOn(backend, 'POST', '/projects/p-1/articles');
    const { document } = made?.body as { document: { content: { type: string }[] } };
    expect(document.content.map((node) => node.type)).toEqual(['table', 'paragraph']);
  });

  it('creates the article for a project that has none', async () => {
    const backend = projectOf([]);
    const pushed = vi.spyOn(window.history, 'pushState');
    await openSources('?source=s-1');

    await insertTable();

    await waitFor(() => expect(pushed).toHaveBeenCalledWith(null, '', expect.stringMatching(/^\/projects\/p-1\/articles\/a-3\/editor\?table=/)));
    expect(commandsOn(backend, 'POST', '/projects/p-1/articles')).toHaveLength(1);
    expect(question()).not.toBeInTheDocument();
  });
});
