import { describe, expect, it } from 'vitest';

import { documentFromJSON } from './schema/schema';
import { emptyParagraphJSON, emptyTableJSON, tableJSON } from './tableDocument';
import { doc } from './testing';

describe('tableJSON', () => {
  const ORIGIN = { sourceId: 's-1', sourceRevision: 3, table: 0, columns: ['Suite', 'Passed'], rows: [2, 4] };
  const built = tableJSON({ header: ['Suite', 'Passed'], rows: [['v2', '6'], ['v4', '']], align: ['left'], origin: ORIGIN });

  it('is a table of a header row and a row for each row, as the stored document has it', () => {
    expect(built.type).toBe('table');
    expect(built.attrs).toMatchObject({ align: ['left', null], origin: ORIGIN });
    expect(built.content?.map((row) => row.content?.map((cell) => cell.type))).toEqual([
      ['tableHeader', 'tableHeader'],
      ['tableCell', 'tableCell'],
      ['tableCell', 'tableCell'],
    ]);
  });

  it('gives a cell with no text no content, and every block an id of its own', () => {
    const empty = built.content?.[2]?.content?.[1];
    expect(empty).toEqual({ type: 'tableCell', attrs: { id: expect.stringMatching(/^[a-z0-9]{10}$/) } });
    const ids = [built.attrs?.id, ...(built.content ?? []).flatMap((row) => (row.content ?? []).map((cell) => cell.attrs?.id))];
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('is a table the editor accepts, with no link unless it is given one', () => {
    expect(() => documentFromJSON(doc(built))).not.toThrow();
    expect(tableJSON({ header: ['A'], rows: [] }).attrs).toMatchObject({ origin: null, align: [null] });
  });
});

describe('the tables the toolbar and the end of an article ask for', () => {
  it('is an empty table of three rows and three columns, header included', () => {
    const empty = emptyTableJSON();
    expect(empty.content).toHaveLength(3);
    expect(empty.content?.every((row) => row.content?.length === 3)).toBe(true);
    expect(JSON.stringify(empty)).not.toContain('"text"');
  });

  it('is an empty paragraph with an id', () => {
    expect(emptyParagraphJSON()).toEqual({ type: 'paragraph', attrs: { id: expect.stringMatching(/^[a-z0-9]{10}$/) } });
  });
});
