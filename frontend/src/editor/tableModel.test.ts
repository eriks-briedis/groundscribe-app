import { describe, expect, it } from 'vitest';

import { documentFromJSON } from './schema/schema';
import { alignmentsOf, columnCount, dataRowCount, describeRows, isValidTable, tablesOf, touchesTable } from './tableModel';
import { doc, paragraph, table, text } from './testing';

const parsed = (...content: Parameters<typeof doc>) => documentFromJSON(doc(...content));

describe('describeRows', () => {
  it('says a run of rows by its ends, however they are ordered', () => {
    expect(describeRows([2, 3, 4])).toBe('rows 2 to 4');
    expect(describeRows([4, 2, 3])).toBe('rows 2 to 4');
  });

  it('says one row by its number, and rows that are not one run by how many there are', () => {
    expect(describeRows([7])).toBe('row 7');
    expect(describeRows([2, 5, 6])).toBe('3 rows');
    expect(describeRows([2, 2])).toBe('2 rows');
    expect(describeRows([])).toBe('no rows');
  });
});

describe('a table read from the document', () => {
  const article = parsed(paragraph('a', text('Before.')), table('t', ['A', 'B'], [['1', '2']], { align: ['left'] }), paragraph('b', text('After.')));
  const [found] = tablesOf(article);

  it('is found at the top level, with where it is', () => {
    expect(tablesOf(article)).toHaveLength(1);
    expect(found?.pos).toBe(article.child(0).nodeSize);
  });

  it('has its columns and data rows counted, and an alignment for each column', () => {
    const node = found?.table;
    if (!node) throw new Error('no table');
    expect([columnCount(node), dataRowCount(node)]).toEqual([2, 1]);
    expect(alignmentsOf(node)).toEqual(['left', null]);
  });

  it('is valid when its first row is the header and every row is as wide', () => {
    expect(found && isValidTable(found.table)).toBe(true);
  });

  it('is not valid when it has too many columns, too many rows, or rows of different widths or kinds', () => {
    const wide = parsed(table('w', Array.from({ length: 13 }, (_, column) => `c${column}`)));
    const long = parsed(table('l', ['A'], Array.from({ length: 101 }, () => ['x'])));
    expect([wide, long].map((node) => isValidTable(node.child(0)))).toEqual([false, false]);

    const uneven = table('u', ['A', 'B'], [['1', '2']]);
    uneven.content?.[1]?.content?.pop();
    expect(isValidTable(parsed(uneven).child(0))).toBe(false);

    const twoHeaders = table('h', ['A'], [['1']]);
    twoHeaders.content?.[1]?.content?.splice(0, 1, { type: 'tableHeader', attrs: { id: 'x' } });
    expect(isValidTable(parsed(twoHeaders).child(0))).toBe(false);
  });

  it('is valid at twelve columns and a hundred rows', () => {
    expect(isValidTable(parsed(table('w', Array.from({ length: 12 }, (_, column) => `c${column}`), [])).child(0))).toBe(true);
    expect(isValidTable(parsed(table('l', ['A'], Array.from({ length: 100 }, () => ['x']))).child(0))).toBe(true);
  });
});

describe('touchesTable', () => {
  const article = parsed(paragraph('a', text('Before.')), table('t', ['A'], [['1']]), paragraph('b', text('After.')));

  it('is true inside a table, and for a range that takes one in', () => {
    const inside = article.child(0).nodeSize + 4;
    expect(touchesTable(article, inside, inside)).toBe(true);
    expect(touchesTable(article, 2, article.content.size - 2)).toBe(true);
  });

  it('is false in the text around it', () => {
    expect(touchesTable(article, 1, 5)).toBe(false);
    expect(touchesTable(article, article.content.size - 6, article.content.size - 1)).toBe(false);
  });
});
