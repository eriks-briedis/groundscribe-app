import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/api/client';
import { fakeBackend, refusal, type RecordedRequest } from '@/test/backend';
import { source } from '@/test/sources';
import { pagedTable, RESULTS, sourceRows, sourceTable } from '@/test/tables';
import type { NodeJSON } from '@/editor';

import { TableFromSourceDialog } from './TableFromSourceDialog';

afterEach(() => vi.unstubAllGlobals());

const RESULTS_CSV = source({ id: 's-1', name: 'results.csv', media_type: 'text/csv' });
const TABLE = sourceTable();

interface Options {
  sources?: Parameters<typeof TableFromSourceDialog>[0]['sources'];
  initial?: Parameters<typeof TableFromSourceDialog>[0]['initial'];
  onInsert?: (table: NodeJSON) => Promise<void>;
}

function open({ sources = [RESULTS_CSV], initial = { sourceId: 's-1', tableIndex: null }, onInsert = async () => undefined }: Options = {}) {
  const onClose = vi.fn();
  const view = render(<TableFromSourceDialog projectId="p-1" sources={sources} initial={initial} onInsert={onInsert} onClose={onClose} />);
  return { ...view, onClose };
}

const dialog = () => screen.getByRole('dialog', { name: 'Table from a source' });
const inDialog = () => within(dialog());
const insertButton = () => inDialog().getByRole('button', { name: 'Insert table' });
const preview = () => inDialog().getByRole('region', { name: 'Preview of the table' });
const previewCells = () => within(preview()).getAllByRole('row').map((row) => [...row.querySelectorAll('th, td')].map((cell) => cell.textContent));

function serveResults(rows = sourceRows(...RESULTS)) {
  return fakeBackend({
    '/projects/p-1/sources/s-1/tables': { tables: [{ ...TABLE, row_count: rows.length }] },
    '/projects/p-1/sources/s-1/tables/0': pagedTable(TABLE, rows),
  });
}

async function untick(...names: string[]) {
  for (const name of names) await userEvent.click(inDialog().getByRole('checkbox', { name }));
}

describe('the dialog that builds a table from a source', () => {
  it('starts with every column and every row when they fit, and previews the table', async () => {
    serveResults();
    open();

    expect(await inDialog().findByText('The table has 4 rows and 5 columns.')).toBeInTheDocument();
    expect(previewCells()[0]).toEqual(['Suite', 'Passed', 'Failed', 'Seconds', 'Notes']);
    expect(previewCells()).toHaveLength(5);
    expect(insertButton()).toBeEnabled();
  });

  it('inserts the three columns and the rows that were chosen, in the order they were put in, linked to the source', async () => {
    const backend = serveResults();
    const onInsert = vi.fn().mockResolvedValue(undefined);
    const { onClose } = open({ onInsert });
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await untick('Failed', 'Seconds');
    await userEvent.click(inDialog().getByRole('button', { name: 'Move Notes up' }));
    await userEvent.click(inDialog().getByRole('radio', { name: 'A range of rows' }));
    await userEvent.clear(inDialog().getByLabelText('From row'));
    await userEvent.type(inDialog().getByLabelText('From row'), '2');
    await userEvent.clear(inDialog().getByLabelText('To row'));
    await userEvent.type(inDialog().getByLabelText('To row'), '3');

    expect(await inDialog().findByText('The table has 2 rows and 3 columns.')).toBeInTheDocument();
    expect(previewCells()).toEqual([
      ['Suite', 'Notes', 'Passed'],
      ['retrieval-v2', 'reranker off', '6'],
      ['retrieval-v3', '', '10'],
    ]);
    await userEvent.click(insertButton());

    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
    const table = onInsert.mock.calls[0]?.[0] as NodeJSON;
    expect(table.attrs).toMatchObject({ origin: { sourceId: 's-1', sourceRevision: 1, table: 0, columns: ['Suite', 'Notes', 'Passed'], rows: [2, 3] }, align: [null, null, null] });
    expect(table.content?.map((row) => row.content?.map((cell) => (cell.content?.[0]?.text ?? '')))).toEqual([
      ['Suite', 'Notes', 'Passed'],
      ['retrieval-v2', 'reranker off', '6'],
      ['retrieval-v3', '', '10'],
    ]);
    expect(backend.requests.filter(({ path }) => path.endsWith('/tables/0'))).toHaveLength(1);
  });

  it('says where a column went when it is moved, and keeps the focus on its buttons when it reaches an end', async () => {
    serveResults();
    open();
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(inDialog().getByRole('button', { name: 'Move Passed up' }));

    expect(inDialog().getByText('Passed moved up: 1 of 5.')).toBeInTheDocument();
    expect(inDialog().getByRole('button', { name: 'Move Passed up' })).toBeDisabled();
    expect(inDialog().getByRole('button', { name: 'Move Passed down' })).toHaveFocus();

    await userEvent.click(inDialog().getByRole('button', { name: 'Move Passed down' }));
    expect(inDialog().getByText('Passed moved down: 2 of 5.')).toBeInTheDocument();
    expect(inDialog().getByRole('button', { name: 'Move Passed down' })).toHaveFocus();
    await userEvent.click(inDialog().getByRole('button', { name: 'Move Notes up' }));
    await userEvent.click(inDialog().getByRole('button', { name: 'Move Notes down' }));
    expect(inDialog().getByRole('button', { name: 'Move Notes up' })).toHaveFocus();
  });

  it('renames a heading and keeps the source\'s name for the link', async () => {
    serveResults();
    const onInsert = vi.fn().mockResolvedValue(undefined);
    open({ onInsert });
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await untick('Failed', 'Seconds', 'Notes');
    await userEvent.clear(inDialog().getByLabelText('Heading for Passed'));
    await userEvent.type(inDialog().getByLabelText('Heading for Passed'), 'Passing');
    expect(previewCells()[0]).toEqual(['Suite', 'Passing']);
    await userEvent.click(insertButton());

    await waitFor(() => expect(onInsert).toHaveBeenCalledOnce());
    const table = onInsert.mock.calls[0]?.[0] as NodeJSON;
    expect(table.attrs?.origin).toMatchObject({ columns: ['Suite', 'Passed'] });
    expect(table.content?.[0]?.content?.map((cell) => cell.content?.[0]?.text)).toEqual(['Suite', 'Passing']);
  });

  it('takes the rows that were ticked', async () => {
    serveResults();
    const onInsert = vi.fn().mockResolvedValue(undefined);
    open({ onInsert });
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(inDialog().getByRole('radio', { name: 'Rows I tick' }));
    expect(await inDialog().findByText('No rows are chosen.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();
    await userEvent.click(inDialog().getByRole('checkbox', { name: /^Row 4:/ }));
    await userEvent.click(inDialog().getByRole('checkbox', { name: /^Row 1:/ }));
    expect(inDialog().getByText('2 rows ticked.')).toBeInTheDocument();
    await userEvent.click(insertButton());

    await waitFor(() => expect(onInsert).toHaveBeenCalledOnce());
    expect((onInsert.mock.calls[0]?.[0] as NodeJSON).attrs?.origin).toMatchObject({ rows: [1, 4] });
  });

  it('finds the rows to tick among thousands by words in any cell, and keeps what was ticked', async () => {
    const rows = sourceRows(...Array.from({ length: 1200 }, (_, row) => [`r${row}`, 'x', 'y', 'z', row === 1150 ? 'The Odd One' : 'w']));
    serveResults(rows);
    const onInsert = vi.fn().mockResolvedValue(undefined);
    open({ onInsert });
    await waitFor(() => expect(inDialog().queryByRole('status', { name: /Reading/ })).not.toBeInTheDocument());
    await userEvent.click(await inDialog().findByRole('radio', { name: 'Rows I tick' }));
    await userEvent.click(await inDialog().findByRole('checkbox', { name: /^Row 3:/ }));

    await userEvent.type(inDialog().getByLabelText('Find rows'), 'odd one');

    const listed = within(inDialog().getByRole('list', { name: 'Rows to tick' })).getAllByRole('checkbox');
    expect(listed).toHaveLength(1);
    expect(listed[0]).toHaveAccessibleName(/^Row 1151:/);
    await userEvent.click(listed[0] as HTMLElement);
    expect(inDialog().getByText('2 rows ticked.')).toBeInTheDocument();
    await userEvent.type(inDialog().getByLabelText('Find rows'), ' not there');
    expect(inDialog().getByText('No row has those words.')).toBeInTheDocument();
    await userEvent.clear(inDialog().getByLabelText('Find rows'));
    expect(within(inDialog().getByRole('list', { name: 'Rows to tick' })).getByRole('checkbox', { name: /^Row 3:/ })).toBeChecked();
    await userEvent.click(insertButton());

    await waitFor(() => expect(onInsert).toHaveBeenCalledOnce());
    expect((onInsert.mock.calls[0]?.[0] as NodeJSON).attrs?.origin).toMatchObject({ rows: [3, 1151] });
  });

  it('takes the rows with certain words in a column, whatever their case', async () => {
    serveResults();
    open();
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(inDialog().getByRole('radio', { name: 'Rows with certain words in a column' }));
    await userEvent.selectOptions(inDialog().getByLabelText('Column'), 'Notes');
    await userEvent.type(inDialog().getByLabelText('Contains'), 'FLAKY');

    expect(await inDialog().findByText('The table has 1 row and 5 columns.')).toBeInTheDocument();
    expect(previewCells()[1]?.[0]).toBe('retrieval-v4');
  });

  it('sorts by a column, as numbers when every value is one, and says which way', async () => {
    serveResults();
    open();
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.selectOptions(inDialog().getByLabelText('Sort by'), 'Seconds');
    expect(previewCells().slice(1).map(([suite]) => suite)).toEqual(['retrieval-v4', 'retrieval-v2', 'retrieval-v1', 'retrieval-v3']);
    await userEvent.click(inDialog().getByRole('radio', { name: 'Largest or last at the top' }));
    expect(previewCells().slice(1).map(([suite]) => suite)).toEqual(['retrieval-v3', 'retrieval-v1', 'retrieval-v2', 'retrieval-v4']);
    await userEvent.selectOptions(inDialog().getByLabelText('Sort by'), 'The order of the source');
    expect(inDialog().queryByRole('radio', { name: 'Largest or last at the top' })).toBeNull();
  });

  it('stops sorting by a column that is no longer in the table', async () => {
    serveResults();
    open();
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.selectOptions(inDialog().getByLabelText('Sort by'), 'Seconds');
    await untick('Seconds');

    expect(inDialog().getByLabelText('Sort by')).toHaveValue('');
  });

  it('says in words that a table holds up to twelve columns, and cannot be inserted with more', async () => {
    const names = Array.from({ length: 14 }, (_, column) => `c${column}`);
    const wide = sourceTable({ columns: names, row_count: 2 });
    fakeBackend({
      '/projects/p-1/sources/s-1/tables': { tables: [wide] },
      '/projects/p-1/sources/s-1/tables/0': pagedTable(wide, sourceRows(names.map((name) => `${name}a`), names.map((name) => `${name}b`))),
    });
    open();

    // A source with so many columns starts with none, and the writer picks.
    expect(await inDialog().findByText('Choose at least one column.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();
    for (const name of names.slice(0, 13)) await userEvent.click(inDialog().getByRole('checkbox', { name }));
    expect(inDialog().getByText('A table holds up to 12 columns, and 13 are chosen. Untick 1 column.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();
    await userEvent.click(inDialog().getByRole('checkbox', { name: 'c12' }));
    expect(insertButton()).toBeEnabled();
  });

  it('says in words that a table holds up to a hundred rows, and offers a way to choose fewer', async () => {
    const rows = sourceRows(...Array.from({ length: 130 }, (_, row) => [`r${row}`, 'x', 'y', 'z', 'w']));
    serveResults(rows);
    open();

    expect(await inDialog().findByText('A table holds up to 100 rows, and 130 are chosen. Choose a range, tick rows, or look for words in a column.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();
    expect(inDialog().getByText('122 more rows not shown here.')).toBeInTheDocument();
    await userEvent.click(inDialog().getByRole('radio', { name: 'A range of rows' }));
    expect(await inDialog().findByText('The table has 100 rows and 5 columns.')).toBeInTheDocument();
    expect(insertButton()).toBeEnabled();
  });

  it('reads a source larger than a page, a page at a time, and cannot insert before it is all read', async () => {
    const rows = sourceRows(...Array.from({ length: 1200 }, (_, row) => [`r${row}`, 'x', 'y', 'z', 'w']));
    const backend = serveResults(rows);
    open();

    await waitFor(() => expect(backend.requests.filter(({ path }) => path.endsWith('/tables/0'))).toHaveLength(3));
    const offsets = backend.requests.filter(({ path }) => path.endsWith('/tables/0')).map(({ query }) => [query.get('offset'), query.get('limit')]);
    expect(offsets).toEqual([['0', '500'], ['500', '500'], ['1000', '500']]);
    await userEvent.click(await inDialog().findByRole('radio', { name: 'A range of rows' }));
    expect(await inDialog().findByText('The table has 100 rows and 5 columns.')).toBeInTheDocument();
    expect(insertButton()).toBeEnabled();
  });

  it('cannot insert the rows read so far when a later page cannot be read, says why, and reads the table again on request', async () => {
    const rows = sourceRows(...Array.from({ length: 1200 }, (_, row) => [`r${row}`, 'x', 'y', 'z', 'w']));
    const page = pagedTable(TABLE, rows);
    let calls = 0;
    fakeBackend({
      '/projects/p-1/sources/s-1/tables': { tables: [{ ...TABLE, row_count: rows.length }] },
      '/projects/p-1/sources/s-1/tables/0': (request: RecordedRequest) => (++calls === 2 ? refusal(404, 'The table is not there.') : page(request)),
    });
    open();

    expect(await inDialog().findByText('The table is not there.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();

    await userEvent.click(inDialog().getByRole('button', { name: 'Try again' }));

    await waitFor(() => expect(inDialog().queryByText('The table is not there.')).not.toBeInTheDocument());
    await waitFor(() => expect(inDialog().queryByRole('status', { name: /Reading/ })).not.toBeInTheDocument());
    await userEvent.click(await inDialog().findByRole('radio', { name: 'A range of rows' }));
    expect(await inDialog().findByText('The table has 100 rows and 5 columns.')).toBeInTheDocument();
    expect(insertButton()).toBeEnabled();
  });

  it('stops, says so, and cannot insert when the source is replaced while its rows are read', async () => {
    const rows = sourceRows(...Array.from({ length: 1200 }, (_, row) => [`r${row}`, 'x', 'y', 'z', 'w']));
    fakeBackend({
      '/projects/p-1/sources/s-1/tables': { tables: [{ ...TABLE, row_count: rows.length }] },
      '/projects/p-1/sources/s-1/tables/0': (request: RecordedRequest) => pagedTable(TABLE, rows, Number(request.query.get('offset')) > 0 ? 2 : 1)(request),
    });
    open();

    expect(await inDialog().findByText('The source was replaced while its rows were being read. Try again.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();
    expect(inDialog().getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('offers a choice of source and of table when there are several, and starts again with the one chosen', async () => {
    const results = sourceTable({ label: 'Results', row_count: 4 });
    const failures = sourceTable({ index: 1, label: 'Failures', columns: ['Test', 'Why'], row_count: 1 });
    const notes = source({ id: 's-2', name: 'notes.md', media_type: 'text/markdown' });
    fakeBackend({
      '/projects/p-1/sources/s-1/tables': { tables: [] },
      '/projects/p-1/sources/s-2/tables': { tables: [results, failures] },
      '/projects/p-1/sources/s-2/tables/0': pagedTable(results, sourceRows(...RESULTS)),
      '/projects/p-1/sources/s-2/tables/1': pagedTable(failures, sourceRows(['t1', 'timeout'])),
    });
    open({ sources: [RESULTS_CSV, notes] });

    expect(await inDialog().findByText('This source has no tables to choose from.')).toBeInTheDocument();
    await userEvent.selectOptions(inDialog().getByLabelText('Source'), 'notes.md');
    expect(await inDialog().findByText('The table has 4 rows and 5 columns.')).toBeInTheDocument();
    expect(within(inDialog().getByLabelText('Table')).getAllByRole('option').map((option) => option.textContent)).toEqual(['Results (4 rows)', 'Failures (1 row)']);
    await userEvent.selectOptions(inDialog().getByLabelText('Table'), 'Failures (1 row)');
    expect(await inDialog().findByText('The table has 1 row and 2 columns.')).toBeInTheDocument();
  });

  it('opens on the table it was asked for', async () => {
    const results = sourceTable({ label: 'Results', row_count: 4 });
    const failures = sourceTable({ index: 1, label: 'Failures', columns: ['Test', 'Why'], row_count: 1 });
    fakeBackend({
      '/projects/p-1/sources/s-1/tables': { tables: [results, failures] },
      '/projects/p-1/sources/s-1/tables/1': pagedTable(failures, sourceRows(['t1', 'timeout'])),
    });
    open({ initial: { sourceId: 's-1', tableIndex: 1 } });

    expect(await inDialog().findByText('The table has 1 row and 2 columns.')).toBeInTheDocument();
    expect(inDialog().getByLabelText('Table')).toHaveValue('1');
  });

  it('says why the table could not be read, and why it could not be inserted, and stays open', async () => {
    serveResults();
    const onInsert = vi.fn().mockRejectedValue(new ApiError(409, 'The article was changed somewhere else.'));
    const { onClose } = open({ onInsert });
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(insertButton());

    expect(await inDialog().findByText('The article was changed somewhere else.')).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(insertButton()).toBeEnabled();
  });

  it('says the server\'s sentence when the table cannot be read', async () => {
    fakeBackend({
      '/projects/p-1/sources/s-1/tables': { tables: [TABLE] },
      '/projects/p-1/sources/s-1/tables/0': () => refusal(404, 'No such table.'),
    });
    open();

    expect(await inDialog().findByText('No such table.')).toBeInTheDocument();
    expect(insertButton()).toBeDisabled();
  });

  it('closes without inserting on Cancel', async () => {
    serveResults();
    const onInsert = vi.fn();
    const { onClose } = open({ onInsert });
    await inDialog().findByText('The table has 4 rows and 5 columns.');

    await userEvent.click(inDialog().getByRole('button', { name: 'Cancel' }));

    expect(onClose).toHaveBeenCalledOnce();
    expect(onInsert).not.toHaveBeenCalled();
  });
});
