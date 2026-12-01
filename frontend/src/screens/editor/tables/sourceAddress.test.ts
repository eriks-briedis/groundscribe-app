import { describe, expect, it } from 'vitest';

import { source } from '@/test/sources';

import { sourceAddress } from './sourceAddress';

const ORIGIN = { sourceId: 's-1', sourceRevision: 2, table: 0, columns: ['Suite'], rows: [5, 3, 4] };
const CSV = source({ id: 's-1', name: 'results.csv', media_type: 'text/csv' });
const TSV = source({ id: 's-1', name: 'results.tsv', media_type: 'text/tab-separated-values' });
const NOTES = source({ id: 's-1', name: 'notes.md', media_type: 'text/markdown' });

describe('sourceAddress', () => {
  it('opens a CSV or TSV file at the revision the table was copied from, at the first of its rows', () => {
    expect(sourceAddress('p-1', [CSV], ORIGIN)).toBe('/projects/p-1/sources?source=s-1&rev=2&at=3');
    expect(sourceAddress('p-1', [TSV], ORIGIN)).toBe('/projects/p-1/sources?source=s-1&rev=2&at=3');
  });

  it('opens a Markdown source at its start, since the rows of a pipe table count within the table', () => {
    expect(sourceAddress('p-1', [NOTES], ORIGIN)).toBe('/projects/p-1/sources?source=s-1&rev=2');
  });

  it('opens the source without a row when the table took none, or the source is not in the list', () => {
    expect(sourceAddress('p-1', [CSV], { ...ORIGIN, rows: [] })).toBe('/projects/p-1/sources?source=s-1&rev=2');
    expect(sourceAddress('p-1', [], ORIGIN)).toBe('/projects/p-1/sources?source=s-1&rev=2');
  });
});
