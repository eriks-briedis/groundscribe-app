import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, refusal } from '@/test/backend';
import { freshTable, sourceRows, sourceTable, tableLink } from '@/test/tables';

import { getFreshTable, getSourceTable, listSourceTables, listTableLinks } from './tables';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

describe('tables', () => {
  it('lists the tables of a source', async () => {
    const tables = [sourceTable(), sourceTable({ index: 1, label: 'Results' })];
    const backend = fakeBackend({ '/projects/p-1/sources/s-1/tables': { tables } });

    await expect(listSourceTables('p-1', 's-1')).resolves.toEqual(tables);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/sources/s-1/tables' });
  });

  it('reads a page of one table, from where it is asked to and no further than it is asked', async () => {
    const page = { columns: ['A'], rows: sourceRows(['x']), row_count: 1, revision: 3 };
    const backend = fakeBackend({ '/projects/p-1/sources/s-1/tables/2': page });

    await expect(getSourceTable('p-1', 's-1', 2, { offset: 500, limit: 500 })).resolves.toEqual(page);
    expect(backend.requests[0]?.query.get('offset')).toBe('500');
    expect(backend.requests[0]?.query.get('limit')).toBe('500');
  });

  it('lists the tables of the article that were made from a source', async () => {
    const links = [tableLink(), tableLink({ table_id: 't-2', state: 'out_of_date' })];
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/tables': { tables: links } });

    await expect(listTableLinks(ARTICLE)).resolves.toEqual(links);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/articles/a-1/tables' });
  });

  it('reads what the source has now for a table', async () => {
    const fresh = freshTable();
    const backend = fakeBackend({ '/projects/p-1/articles/a-1/tables/t-1/fresh': fresh });

    await expect(getFreshTable(ARTICLE, 't-1')).resolves.toEqual(fresh);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1/articles/a-1/tables/t-1/fresh' });
  });

  it('carries the server\'s sentence when there is no such table', async () => {
    fakeBackend({ '/projects/p-1/sources/s-1/tables/5': () => refusal(404, 'No such table.') });

    await expect(getSourceTable('p-1', 's-1', 5)).rejects.toMatchObject({ status: 404, detail: 'No such table.' });
  });
});
