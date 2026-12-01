import { describe, expect, it } from 'vitest';

import { RESULTS, sourceRows } from '@/test/tables';

import { chosenColumns, chosenRows, plannedTable, refusalOf, startingChoice, type TableChoice } from './tablePlan';

const NAMES = ['Suite', 'Passed', 'Failed', 'Seconds', 'Notes'];
const ROWS = sourceRows(...RESULTS);

const choice = (overrides: Partial<TableChoice> = {}): TableChoice => ({ ...startingChoice(NAMES), ...overrides });
const numbers = (rows: readonly { row: number }[]) => rows.map(({ row }) => row);

describe('startingChoice', () => {
  it('has every column and every row when the columns fit in a table', () => {
    expect(chosenColumns(startingChoice(NAMES)).map(({ name }) => name)).toEqual(NAMES);
    expect(startingChoice(NAMES)).toMatchObject({ rows: { mode: 'all' }, sort: null });
  });

  it('has no column of a source with more than twelve, so that the writer picks them', () => {
    const wide = Array.from({ length: 40 }, (_, column) => `c${column}`);
    expect(chosenColumns(startingChoice(wide))).toEqual([]);
    expect(startingChoice(wide).columns).toHaveLength(40);
  });
});

describe('chosenRows', () => {
  it('takes all of them, in the source\'s order', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice()))).toEqual([1, 2, 3, 4]);
  });

  it('takes a range, by the source\'s row numbers, both ends included', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'range', from: 2, to: 3 } })))).toEqual([2, 3]);
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'range', from: 3, to: 99 } })))).toEqual([3, 4]);
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'range', from: 4, to: 2 } })))).toEqual([]);
  });

  it('takes the ticked rows, in the source\'s order whatever the order they were ticked in', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'ticked', rows: new Set([4, 1]) } })))).toEqual([1, 4]);
  });

  it('takes the rows whose value in a column has the words in it, however they are cased', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'contains', column: 'Notes', words: 'FLAKY' } })))).toEqual([4]);
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'contains', column: 'Suite', words: 'v' } })))).toEqual([1, 2, 3, 4]);
  });

  it('takes every row when there are no words to look for, or no such column', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'contains', column: 'Notes', words: '  ' } })))).toEqual([1, 2, 3, 4]);
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'contains', column: 'Gone', words: 'x' } })))).toEqual([1, 2, 3, 4]);
  });

  it('sorts numbers as numbers when every value is one, so that 9.5 comes before 38.0', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice({ sort: { column: 'Seconds', direction: 'ascending' } })))).toEqual([4, 2, 1, 3]);
    expect(numbers(chosenRows(ROWS, NAMES, choice({ sort: { column: 'Seconds', direction: 'descending' } })))).toEqual([3, 1, 2, 4]);
  });

  it('sorts as text when a value is not a number, and without regard to case', () => {
    const rows = sourceRows(['b', '10'], ['A', '9'], ['c', 'n/a']);
    const names = ['Name', 'Value'];
    expect(numbers(chosenRows(rows, names, { ...startingChoice(names), sort: { column: 'Name', direction: 'ascending' } }))).toEqual([2, 1, 3]);
    expect(numbers(chosenRows(rows, names, { ...startingChoice(names), sort: { column: 'Value', direction: 'ascending' } }))).toEqual([1, 2, 3]);
  });

  it('sorts only the rows that were chosen, and leaves rows that tie in the source\'s order, whichever way it sorts', () => {
    const tied = sourceRows(['a', '1'], ['b', '1'], ['c', '0']);
    const names = ['Name', 'Value'];
    const ties = (direction: 'ascending' | 'descending') => numbers(chosenRows(tied, names, { ...startingChoice(names), sort: { column: 'Value', direction } }));
    expect(ties('ascending')).toEqual([3, 1, 2]);
    expect(ties('descending')).toEqual([1, 2, 3]);
    expect(numbers(chosenRows(ROWS, NAMES, choice({ rows: { mode: 'range', from: 1, to: 2 }, sort: { column: 'Seconds', direction: 'ascending' } })))).toEqual([2, 1]);
  });

  it('does not sort by a column the source does not have', () => {
    expect(numbers(chosenRows(ROWS, NAMES, choice({ sort: { column: 'Gone', direction: 'descending' } })))).toEqual([1, 2, 3, 4]);
  });
});

describe('plannedTable', () => {
  it('has the chosen columns in the writer\'s order, and the source\'s names for the link, whatever the headings say', () => {
    const arranged: TableChoice = {
      columns: [
        { name: 'Passed', chosen: true, heading: 'Passing' },
        { name: 'Failed', chosen: false, heading: 'Failed' },
        { name: 'Suite', chosen: true, heading: 'Suite' },
      ],
      rows: { mode: 'range', from: 2, to: 3 },
      sort: { column: 'Passed', direction: 'descending' },
    };
    const planned = plannedTable(ROWS, NAMES, arranged);
    expect(planned.header).toEqual(['Passing', 'Suite']);
    expect(planned.rows).toEqual([['10', 'retrieval-v3'], ['6', 'retrieval-v2']]);
    expect(planned.origin).toEqual({ columns: ['Passed', 'Suite'], rows: [3, 2] });
  });

  it('uses the source\'s name for a heading that was cleared, and copies each value as it is', () => {
    const planned = plannedTable(ROWS, NAMES, choice({ columns: [{ name: 'Seconds', chosen: true, heading: ' ' }, { name: 'Notes', chosen: true, heading: 'Notes' }], rows: { mode: 'range', from: 3, to: 3 } }));
    expect(planned.header).toEqual(['Seconds', 'Notes']);
    expect(planned.rows).toEqual([['52.25', '']]);
  });
});

describe('refusalOf', () => {
  it('says nothing for a table that fits', () => {
    expect(refusalOf(12, 100)).toBeNull();
    expect(refusalOf(1, 1)).toBeNull();
  });

  it('says in words what is wrong: no column, too many, no row, too many', () => {
    expect(refusalOf(0, 5)).toBe('Choose at least one column.');
    expect(refusalOf(13, 5)).toBe('A table holds up to 12 columns, and 13 are chosen. Untick 1 column.');
    expect(refusalOf(15, 5)).toBe('A table holds up to 12 columns, and 15 are chosen. Untick 3 columns.');
    expect(refusalOf(3, 0)).toBe('No rows are chosen.');
    expect(refusalOf(3, 101)).toBe('A table holds up to 100 rows, and 101 are chosen. Choose a range, tick rows, or look for words in a column.');
  });
});
