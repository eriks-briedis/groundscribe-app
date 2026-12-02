import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument } from '@/api/articles';
import { address } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { OPENED, conflictAnswer, savedAs } from '@/test/editorScreen';
import { detailOf, pagedSegments, source } from '@/test/sources';
import { openSources, sourcesBackend } from '@/test/sourcesScreen';
import { pagedTable, RESULTS, sourceRows, sourceTable } from '@/test/tables';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => vi.unstubAllGlobals());

const RESULTS_CSV = source({ id: 's-1', name: 'results.csv', media_type: 'text/csv' });
const NOTES = source({ id: 's-2', name: 'notes.md', media_type: 'text/markdown' });
const TABLE = sourceTable({ label: 'results.csv' });

const EMPTY: OpenedDocument = {
  ...OPENED,
  document: { type: 'doc', content: [{ type: 'paragraph', attrs: { id: 'p-1' } }] },
  etag: 'etag-empty',
};

/** The server for the sources, an article that is `current`, and the tables of `results.csv`. */
function tablesBackend(current: OpenedDocument = OPENED, save: (request: RecordedRequest) => unknown = () => savedAs('etag-1', 4)) {
  return sourcesBackend([RESULTS_CSV, NOTES], {
    '/projects/p-1/articles/a-1/document': (request: RecordedRequest) => (request.method === 'GET' ? current : save(request)),
    '/projects/p-1/sources/s-1': detailOf(RESULTS_CSV),
    '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments([]),
    '/projects/p-1/sources/s-1/tables': { tables: [TABLE] },
    '/projects/p-1/sources/s-1/tables/0': pagedTable(TABLE, sourceRows(...RESULTS)),
    '/projects/p-1/sources/s-2': detailOf(NOTES),
    '/projects/p-1/sources/s-2/revisions/1/segments': pagedSegments([]),
    '/projects/p-1/sources/s-2/tables': {
      tables: [sourceTable({ label: 'Results', row_count: 4 }), sourceTable({ index: 1, label: 'Failures', columns: ['Test', 'Why'], row_count: 1 })],
    },
    '/projects/p-1/sources/s-2/tables/1': pagedTable(sourceTable({ index: 1, columns: ['Test', 'Why'] }), sourceRows(['t1', 'timeout'])),
  });
}

const saves = (backend: ReturnType<typeof tablesBackend>) => backend.commands.filter((command) => command.method === 'PUT');
const viewer = () => within(screen.getByLabelText('Text of the selected source'));

describe('inserting a table from the Sources screen', () => {
  it('offers to insert the table of a source that has one, and says how big it is', async () => {
    tablesBackend();
    await openSources();

    expect(await viewer().findByRole('button', { name: 'Insert as table' })).toBeInTheDocument();
    expect(viewer().getByText('A table of 4 rows.')).toBeInTheDocument();
  });

  it('offers nothing for a source that has no table, or is not a kind that can have one', async () => {
    sourcesBackend([source({ id: 's-3', name: 'plain.txt', media_type: 'text/plain' })], {
      '/projects/p-1/sources/s-3': detailOf(source({ id: 's-3' })),
      '/projects/p-1/sources/s-3/revisions/1/segments': pagedSegments([]),
    });
    await openSources();

    expect(await viewer().findByText('plain.txt')).toBeInTheDocument();
    expect(viewer().queryByRole('button', { name: /Insert/ })).not.toBeInTheDocument();
  });

  it('offers each table of a Markdown source on its own, opening the dialog on that table', async () => {
    tablesBackend();
    await openSources('?source=s-2');

    const insert = await viewer().findByRole('button', { name: 'Insert as table: Failures' });
    expect(viewer().getByRole('button', { name: 'Insert as table: Results' })).toBeInTheDocument();
    await userEvent.click(insert);

    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    expect(await within(dialog).findByText('The table has 1 row and 2 columns.')).toBeInTheDocument();
    expect(within(dialog).queryByLabelText('Source')).not.toBeInTheDocument();
  });

  it('puts the table at the end of the article, before the empty paragraph a new article ends with, and opens the editor at it', async () => {
    const backend = tablesBackend(EMPTY);
    const pushed = vi.spyOn(window.history, 'pushState');
    await openSources('?source=s-1');
    await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    await waitFor(() => expect(address()).toMatch(/^\/projects\/p-1\/articles\/a-1\/editor/));
    expect(saves(backend)).toHaveLength(1);
    const { document, base_etag: etag } = saves(backend)[0]?.body as { document: { content: { type: string; attrs: { id: string; origin?: unknown } }[] }; base_etag: string };
    expect(etag).toBe('etag-empty');
    expect(document.content.map((node) => node.type)).toEqual(['table', 'paragraph']);
    expect(document.content[0]?.attrs).toMatchObject({ origin: { sourceId: 's-1', sourceRevision: 1, table: 0, rows: [1, 2, 3, 4] } });
    // The editor is opened at the table, by its id.
    expect(pushed).toHaveBeenCalledWith(null, '', `/projects/p-1/articles/a-1/editor?table=${document.content[0]?.attrs.id}`);
  });

  it('puts the table after what is written, and an empty paragraph after it', async () => {
    const backend = tablesBackend();
    await openSources('?source=s-1');
    await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    const { document } = saves(backend)[0]?.body as { document: { content: { type: string }[] } };
    expect(document.content.map((node) => node.type)).toEqual([...(OPENED.document as { content: { type: string }[] }).content.map((node) => node.type), 'table', 'paragraph']);
  });

  it('says that the article was changed elsewhere, and does not leave the screen or overwrite it', async () => {
    const backend = tablesBackend(OPENED, conflictAnswer);
    await openSources('?source=s-1');
    await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    expect(await within(dialog).findByText('The article changed.')).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/sources?source=s-1');
    expect(saves(backend)[0]?.body).toMatchObject({ force: false });
  });

  it('says the server\'s sentence when the article cannot hold the table', async () => {
    tablesBackend(OPENED, () => refusal(422, 'The article contains a table with 14 columns.'));
    await openSources('?source=s-1');
    await userEvent.click(await viewer().findByRole('button', { name: 'Insert as table' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    expect(await within(dialog).findByText('The article contains a table with 14 columns.')).toBeInTheDocument();
  });
});
