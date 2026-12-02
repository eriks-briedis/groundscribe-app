import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { doc, paragraph, stubLayout, table, text } from '@/editor/testing';
import type { DocumentJSON } from '@/editor';
import { address } from '@/test/app';
import { refusal } from '@/test/backend';
import { OPENED, articleBackend, liveEditor, openEditor, savedAs, saves } from '@/test/editorScreen';
import { source } from '@/test/sources';
import { freshTable, pagedTable, RESULTS, sourceRows, sourceTable, tableLink } from '@/test/tables';
import { stubWindowWidth } from '@/test/windowWidth';

import { REFRESH_DELAY_MS } from '../useRefreshedList';

beforeEach(() => {
  stubLayout();
  stubWindowWidth(1440);
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const ORIGIN = { sourceId: 's-1', sourceRevision: 1, table: 0, columns: ['Suite', 'Passed'], rows: [2, 3] };
const RESULTS_CSV = source({ id: 's-1', name: 'results.csv', media_type: 'text/csv' });

const withTable = (): OpenedDocument => {
  const document: DocumentJSON = doc(
    paragraph('intro', text('We ran the suites.')),
    table('t-1', ['Suite', 'Passed'], [['retrieval-v2', '6'], ['retrieval-v3', '10']], { origin: ORIGIN }),
    paragraph('outro', text('Done.')),
  );
  return { ...OPENED, document: document as unknown as StoredDocument };
};

const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

type Routes = NonNullable<Parameters<typeof articleBackend>[1]>;

/** The editor of an article with one table made from `results.csv`, which the server says stands as `link` says. */
async function openWithTable(link = tableLink(), extra: Routes = {}) {
  const backend = articleBackend(() => savedAs('etag-1', 4), {
    '/projects/p-1/sources': [RESULTS_CSV],
    '/projects/p-1/articles/a-1/tables': { tables: [link] },
    '/projects/p-1/articles/a-1/tables/t-1/fresh': freshTable(),
    ...extra,
  }, withTable());
  await openEditor();
  await advance(REFRESH_DELAY_MS);
  return backend;
}

const line = () => within(screen.getByRole('group', { name: 'Where this table is from' }));
const cellsOfTable = () => [...liveEditor().state.doc.child(1).children].map((row) => row.children.map((cell) => cell.textContent));

describe('a table made from a source, in the editor', () => {
  it('says where it is from and which rows, and links to the source at the first row of the revision it was copied from', async () => {
    await openWithTable();

    expect(await screen.findByRole('group', { name: 'Where this table is from' })).toHaveTextContent('From results.csv, rows 2 to 3.');
    expect(line().getByRole('link', { name: 'results.csv' })).toHaveAttribute('href', '/projects/p-1/sources?source=s-1&rev=1&at=2');
    expect(line().queryByRole('button', { name: 'Update from source' })).not.toBeInTheDocument();
  });

  it('says that the source has changed when the server does, with the one button that updates the table', async () => {
    await openWithTable(tableLink({ state: 'out_of_date', stale: [{ row_index: 0, column_index: 1, now: '7' }] }));

    expect(await line().findByText(/The source has changed\./)).toBeInTheDocument();
    expect(line().getByRole('button', { name: 'Update from source' })).toBeInTheDocument();
  });

  it('marks a cell that was changed by hand, and says what the source says there', async () => {
    await openWithTable(tableLink({ changed_by_hand: [{ row_index: 0, column_index: 1 }] }));

    await waitFor(() => expect(document.querySelector('.table-cell--by-hand')).not.toBeNull());
    expect(document.querySelector('.table-cell--by-hand')).toHaveTextContent('6');
    expect(document.querySelector('.table-cell--by-hand')).toHaveAttribute('title', 'Changed by hand; the source says "7".');
  });

  it('says plainly that rows or columns are gone from the source when the table is otherwise current, with no button', async () => {
    await openWithTable(tableLink({ missing_rows: [3] }));

    expect(await line().findByText(/Some rows or columns this table took are gone from the source\./)).toBeInTheDocument();
    expect(line().queryByRole('button', { name: 'Update from source' })).not.toBeInTheDocument();
  });

  it('marks a cell changed by hand where it is when a row before it has been taken out since the article was saved', async () => {
    await openWithTable(tableLink({ changed_by_hand: [{ row_index: 1, column_index: 1 }] }));
    await waitFor(() => expect(document.querySelectorAll('.table-cell--by-hand')).toHaveLength(1));
    expect(document.querySelector('.table-cell--by-hand')).toHaveTextContent('10');

    // The first data row is taken out: the cell the server counted second is now the first.
    act(() => {
      const { state, view } = liveEditor();
      const row = state.doc.child(1).child(1);
      const start = state.doc.child(0).nodeSize + 1 + state.doc.child(1).child(0).nodeSize;
      view.dispatch(state.tr.delete(start, start + row.nodeSize).setNodeAttribute(state.doc.child(0).nodeSize, 'origin', { ...ORIGIN, rows: [3] }));
    });

    await waitFor(() => expect(document.querySelector('.table-cell--by-hand')).toHaveTextContent('10'));
    expect(document.querySelectorAll('.table-cell--by-hand')).toHaveLength(1);
  });

  it('says that the source has been removed, and offers no update', async () => {
    await openWithTable(tableLink({ state: 'source_removed', source_title: null }), { '/projects/p-1/sources': [] });

    expect(await screen.findByRole('group', { name: 'Where this table is from' })).toHaveTextContent('The source of this table has been removed, so it stays as it is.');
    expect(screen.queryByRole('button', { name: 'Update from source' })).not.toBeInTheDocument();
  });

  it('asks again how it stands after the article has been saved', async () => {
    const backend = await openWithTable();
    // The sources arrive after the table links do, which asks again once.
    await advance(REFRESH_DELAY_MS);
    const reads = () => backend.requests.filter((request) => request.method === 'GET' && request.path === '/projects/p-1/articles/a-1/tables').length;
    const before = reads();

    act(() => liveEditor().commands.insertContentAt(1, 'x'));
    await advance(2000);
    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    await advance(REFRESH_DELAY_MS);

    expect(reads()).toBe(before + 1);
  });
});

describe('Update from source', () => {
  const outOfDate = () => tableLink({ state: 'out_of_date', stale: [{ row_index: 0, column_index: 1, now: '7' }] });

  it('asks first, says how many cells change, and changes them as one step that can be undone', async () => {
    const backend = await openWithTable(outOfDate());
    await userEvent.click(await line().findByRole('button', { name: 'Update from source' }));

    const dialog = await screen.findByRole('dialog', { name: 'Update this table from its source?' });
    expect(dialog).toHaveTextContent('1 cell will change to what the source says now. You can undo this.');
    expect(cellsOfTable()).toEqual([['Suite', 'Passed'], ['retrieval-v2', '6'], ['retrieval-v3', '10']]);
    expect(saves(backend)).toHaveLength(0);

    await userEvent.click(within(dialog).getByRole('button', { name: 'Update table' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(cellsOfTable()).toEqual([['Suite', 'Passed'], ['retrieval-v2', '7'], ['retrieval-v3', '10']]);
    expect(liveEditor().state.doc.child(1).attrs.origin).toMatchObject({ sourceRevision: 2 });
    act(() => void liveEditor().commands.undo());
    expect(cellsOfTable()[1]).toEqual(['retrieval-v2', '6']);
  });

  it('says that edits by hand are replaced, and how many of the cells that change were edited', async () => {
    await openWithTable(tableLink({ state: 'out_of_date', changed_by_hand: [{ row_index: 0, column_index: 1 }, { row_index: 1, column_index: 0 }], stale: [{ row_index: 0, column_index: 1, now: '7' }] }), {
      '/projects/p-1/articles/a-1/tables/t-1/fresh': freshTable({ rows: [{ row: 2, cells: ['retrieval-v2', '7'] }, { row: 3, cells: ['retrieval-v3', '10'] }] }),
    });
    await userEvent.click(await line().findByRole('button', { name: 'Update from source' }));

    const dialog = await screen.findByRole('dialog', { name: 'Update this table from its source?' });
    expect(dialog).toHaveTextContent('1 cell will change to what the source says now. 1 of them was edited by hand, and that edit is replaced.');
  });

  it('says so when nothing would change, and when rows or columns are gone from the source', async () => {
    await openWithTable(tableLink({ state: 'out_of_date', missing_rows: [3] }), {
      '/projects/p-1/articles/a-1/tables/t-1/fresh': freshTable({ rows: [{ row: 2, cells: ['retrieval-v2', '6'] }, { row: 3, cells: [null, null] }] }),
    });
    await userEvent.click(await line().findByRole('button', { name: 'Update from source' }));

    expect(await screen.findByRole('dialog', { name: 'Update this table from its source?' })).toHaveTextContent(
      'No cell changes: the cells the source still has already say what it says. It will count as up to date. Rows or columns that are gone from the source stay as they are.',
    );
  });

  it('counts the cells that were edited by hand by the source\'s row and column, when a row before them has been taken out since the article was saved', async () => {
    // Saved: rows 2 and 3, and the cell of row 3, column Passed, was edited by hand. The source now says 11 there.
    await openWithTable(tableLink({ state: 'out_of_date', changed_by_hand: [{ row_index: 1, column_index: 1 }], stale: [{ row_index: 1, column_index: 1, now: '11' }] }), {
      '/projects/p-1/articles/a-1/tables/t-1/fresh': freshTable({ rows: [{ row: 2, cells: ['retrieval-v2', '6'] }, { row: 3, cells: ['retrieval-v3', '11'] }] }),
    });
    act(() => {
      const { state, view } = liveEditor();
      const start = state.doc.child(0).nodeSize + 1 + state.doc.child(1).child(0).nodeSize;
      view.dispatch(state.tr.delete(start, start + state.doc.child(1).child(1).nodeSize).setNodeAttribute(state.doc.child(0).nodeSize, 'origin', { ...ORIGIN, rows: [3] }));
    });
    await userEvent.click(await line().findByRole('button', { name: 'Update from source' }));

    expect(await screen.findByRole('dialog', { name: 'Update this table from its source?' })).toHaveTextContent(
      '1 cell will change to what the source says now. 1 of them was edited by hand, and that edit is replaced.',
    );
  });

  it('changes nothing when the writer cancels', async () => {
    await openWithTable(outOfDate());
    await userEvent.click(await line().findByRole('button', { name: 'Update from source' }));

    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }));

    expect(cellsOfTable()[1]).toEqual(['retrieval-v2', '6']);
  });

  it('says the server\'s sentence when it cannot say what the source has now', async () => {
    await openWithTable(outOfDate(), { '/projects/p-1/articles/a-1/tables/t-1/fresh': () => refusal(404, 'The source of this table has been removed.') });

    await userEvent.click(await line().findByRole('button', { name: 'Update from source' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('The source of this table has been removed.');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('the evidence column', () => {
  it('lists the tables made from sources with where each stands, and brings one into view', async () => {
    await openWithTable(tableLink({ state: 'out_of_date' }));

    const section = within(await screen.findByRole('region', { name: 'Tables from sources' }));
    expect(section.getByText('results.csv, rows 2 to 3')).toBeInTheDocument();
    expect(section.getByText('Out of date')).toBeInTheDocument();
    await userEvent.click(section.getByRole('button', { name: /^Show the table from results.csv/ }));
    expect(liveEditor().state.selection.$from.parent.textContent).toBe('Suite');
  });

  it('updates a table from its entry, with the same question', async () => {
    await openWithTable(tableLink({ state: 'out_of_date', stale: [{ row_index: 0, column_index: 1, now: '7' }] }));

    await userEvent.click(await within(await screen.findByRole('region', { name: 'Tables from sources' })).findByRole('button', { name: 'Update from source: results.csv, rows 2 to 3' }));

    expect(await screen.findByRole('dialog', { name: 'Update this table from its source?' })).toBeInTheDocument();
  });

  it('lists nothing when no table is made from a source', async () => {
    articleBackend();
    await openEditor();
    await advance(REFRESH_DELAY_MS);

    expect(screen.queryByRole('region', { name: 'Tables from sources' })).not.toBeInTheDocument();
  });
});

describe('putting a table in the article from the editor', () => {
  const TABLE = sourceTable({ label: 'results.csv' });

  it('chooses one from a source in the Table menu, and puts it after the caret with its link to the source', async () => {
    const backend = articleBackend(() => savedAs('etag-1', 4), {
      '/projects/p-1/sources': [RESULTS_CSV],
      '/projects/p-1/articles/a-1/tables': { tables: [] },
      '/projects/p-1/sources/s-1/tables': { tables: [TABLE] },
      '/projects/p-1/sources/s-1/tables/0': pagedTable(TABLE, sourceRows(...RESULTS)),
    });
    await openEditor();
    await advance(REFRESH_DELAY_MS);

    await userEvent.click(within(screen.getByRole('toolbar', { name: 'Formatting' })).getByRole('button', { name: 'Table' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'From a source…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Table from a source' });
    await within(dialog).findByText('The table has 4 rows and 5 columns.');
    await userEvent.click(within(dialog).getByRole('checkbox', { name: 'Failed' }));
    await userEvent.click(within(dialog).getByRole('checkbox', { name: 'Seconds' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert table' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    const inserted = liveEditor().state.doc.children.find((node) => node.type.name === 'table');
    expect(inserted?.attrs.origin).toMatchObject({ sourceId: 's-1', columns: ['Suite', 'Passed', 'Notes'], rows: [1, 2, 3, 4] });
    expect(await screen.findByRole('group', { name: 'Where this table is from' })).toHaveTextContent('From results.csv, rows 1 to 4.');
    await advance(2000);
    await waitFor(() => expect(saves(backend)).toHaveLength(1));
    expect(JSON.stringify(saves(backend)[0]?.body)).toContain('"origin":{"sourceId":"s-1"');
  });

  it('says there is nothing to choose from when no source has a table', async () => {
    articleBackend(() => savedAs('etag-1', 4), { '/projects/p-1/sources': [source({ id: 's-9', name: 'plain.txt', media_type: 'text/plain' })], '/projects/p-1/articles/a-1/tables': { tables: [] } });
    await openEditor();
    await advance(REFRESH_DELAY_MS);

    await userEvent.click(within(screen.getByRole('toolbar', { name: 'Formatting' })).getByRole('button', { name: 'Table' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'From a source…' }));

    expect(await screen.findByText(/None of the sources has a table to choose from/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Insert table' })).toBeDisabled();
  });
});

describe('opening the editor at a table', () => {
  it('scrolls to the table named in the address, and takes the name out of it', async () => {
    articleBackend(() => savedAs('etag-1', 4), { '/projects/p-1/sources': [RESULTS_CSV], '/projects/p-1/articles/a-1/tables': { tables: [tableLink()] } }, withTable());

    await openEditor('/projects/p-1/articles/a-1/editor?table=t-1');

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
    expect(liveEditor().state.selection.$from.parent.textContent).toBe('Suite');
  });
});
