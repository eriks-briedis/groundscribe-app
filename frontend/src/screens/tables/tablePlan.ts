/**
 * What a writer's choices make of a source's table: which rows, in which order, under which headings.
 *
 * Only choosing: nothing is computed, and every value is copied as the source has it. The choices are plain
 * data, so the same ones give the same table, and the limits of a table are said here in sentences.
 */
import { MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, type TableOrigin } from '@/editor';
import type { SourceRow } from '@/api/tables';

/** A column of the source as the writer arranges it: whether it is in the table, and what its heading says. */
export interface ColumnChoice {
  /** The source's name for the column, which is how the column is found again. */
  name: string;
  chosen: boolean;
  heading: string;
}

export type RowChoice =
  | { mode: 'all' }
  /** From one row number to another, both included. */
  | { mode: 'range'; from: number; to: number }
  | { mode: 'ticked'; rows: ReadonlySet<number> }
  /** The rows whose value in a column has these words in it, however they are cased. */
  | { mode: 'contains'; column: string; words: string };

export interface Sorting {
  column: string;
  direction: 'ascending' | 'descending';
}

export interface TableChoice {
  /** All the source's columns, in the order the writer put them. The table has the chosen ones, in that order. */
  columns: readonly ColumnChoice[];
  rows: RowChoice;
  sort: Sorting | null;
}

/** A fresh choice: every column when they fit in a table, none when they do not, and all the rows. */
export function startingChoice(columns: readonly string[]): TableChoice {
  const fits = columns.length <= MAX_TABLE_COLUMNS;
  return { columns: columns.map((name) => ({ name, chosen: fits, heading: name })), rows: { mode: 'all' }, sort: null };
}

const NUMBER = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/;

const isNumber = (value: string): boolean => NUMBER.test(value.trim());

function filtered(rows: readonly SourceRow[], names: readonly string[], choice: RowChoice): SourceRow[] {
  switch (choice.mode) {
    case 'all':
      return [...rows];
    case 'range':
      return rows.filter(({ row }) => row >= choice.from && row <= choice.to);
    case 'ticked':
      return rows.filter(({ row }) => choice.rows.has(row));
    case 'contains': {
      const at = names.indexOf(choice.column);
      const wanted = choice.words.trim().toLowerCase();
      return wanted === '' || at < 0 ? [...rows] : rows.filter(({ cells }) => (cells[at] ?? '').toLowerCase().includes(wanted));
    }
  }
}

/** The rows in the order of the sort: as numbers when every value is one, as text otherwise; rows that tie stay in the source's order. */
function sorted(rows: readonly SourceRow[], at: number, direction: Sorting['direction']): SourceRow[] {
  const value = ({ cells }: SourceRow) => cells[at] ?? '';
  const numeric = rows.every((row) => isNumber(value(row)));
  const compare = numeric
    ? (a: SourceRow, b: SourceRow) => Number(value(a)) - Number(value(b))
    : (a: SourceRow, b: SourceRow) => value(a).localeCompare(value(b), undefined, { sensitivity: 'base' });
  const sign = direction === 'ascending' ? 1 : -1;
  return [...rows].sort((a, b) => sign * compare(a, b));
}

/** The rows of the table the choice makes, in its order, each with the source's row number. */
export function chosenRows(rows: readonly SourceRow[], names: readonly string[], choice: TableChoice): SourceRow[] {
  const kept = filtered(rows, names, choice.rows);
  const at = choice.sort ? names.indexOf(choice.sort.column) : -1;
  return choice.sort && at >= 0 ? sorted(kept, at, choice.sort.direction) : kept;
}

export const chosenColumns = (choice: TableChoice): ColumnChoice[] => choice.columns.filter(({ chosen }) => chosen);

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** Why the choice cannot be made a table, in a sentence, or `null` when it can. */
export function refusalOf(columns: number, rows: number): string | null {
  if (columns === 0) return 'Choose at least one column.';
  if (columns > MAX_TABLE_COLUMNS) {
    return `A table holds up to ${MAX_TABLE_COLUMNS} columns, and ${columns} are chosen. Untick ${plural(columns - MAX_TABLE_COLUMNS, 'column', 'columns')}.`;
  }
  if (rows === 0) return 'No rows are chosen.';
  if (rows > MAX_TABLE_ROWS) {
    return `A table holds up to ${MAX_TABLE_ROWS} rows, and ${rows} are chosen. Choose a range, tick rows, or look for words in a column.`;
  }
  return null;
}

/** What the choice is made into: the headings, the values row by row, and the link to the source. */
export interface PlannedTable {
  header: string[];
  rows: string[][];
  origin: Omit<TableOrigin, 'sourceId' | 'sourceRevision' | 'table'>;
}

export function plannedTable(rows: readonly SourceRow[], names: readonly string[], choice: TableChoice): PlannedTable {
  const columns = chosenColumns(choice);
  const places = columns.map(({ name }) => names.indexOf(name));
  const taken = chosenRows(rows, names, choice);
  return {
    // A heading cleared by the writer is the source's name again.
    header: columns.map(({ name, heading }) => (heading.trim() === '' ? name : heading.trim())),
    rows: taken.map(({ cells }) => places.map((place) => cells[place] ?? '')),
    origin: { columns: columns.map(({ name }) => name), rows: taken.map(({ row }) => row) },
  };
}
