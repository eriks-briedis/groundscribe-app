import { useState } from 'react';

import type { SourceRow } from '@/api/tables';
import { MAX_TABLE_ROWS } from '@/editor';
import { Button } from '@/ui/Button';
import { Checkbox } from '@/ui/Checkbox';
import { RadioGroup } from '@/ui/Radio';
import { Select } from '@/ui/Select';
import { TextField } from '@/ui/TextField';

import type { RowChoice } from './tablePlan';

/** How many rows are listed to tick at first, and each time more are asked for. */
const LISTED = 100;

type Mode = RowChoice['mode'];

interface RowChoicesProps {
  /** The source's names of the columns. */
  columns: readonly string[];
  rows: readonly SourceRow[];
  /** How many rows the table has, which are not all read while they are being read. */
  total: number;
  value: RowChoice;
  onChange: (choice: RowChoice) => void;
}

/** What a row says of itself in a list to tick from: its first few values. */
const summary = ({ row, cells }: SourceRow) => `Row ${row}: ${cells.filter((cell) => cell !== '').slice(0, 3).join(', ')}`;

function Ticked({ rows, value, onChange }: Pick<RowChoicesProps, 'rows'> & { value: ReadonlySet<number>; onChange: (rows: ReadonlySet<number>) => void }) {
  const [listed, setListed] = useState(LISTED);
  const [words, setWords] = useState('');
  const wanted = words.trim().toLowerCase();
  const found = wanted === '' ? rows : rows.filter(({ cells }) => cells.some((cell) => cell.toLowerCase().includes(wanted)));
  const toggle = (row: number) => onChange(new Set(value.has(row) ? [...value].filter((other) => other !== row) : [...value, row]));

  return (
    <div className="table-rows__ticked">
      <TextField
        label="Find rows"
        size="md"
        value={words}
        onChange={(event) => {
          setWords(event.target.value);
          setListed(LISTED);
        }}
        hint="Lists the rows that have these words in any cell. What you ticked stays ticked."
      />
      <p className="table-choices__summary" role="status">{`${value.size} ${value.size === 1 ? 'row' : 'rows'} ticked.`}</p>
      {found.length === 0 ? <p className="muted">No row has those words.</p> : null}
      <ul className="table-rows__list scroll-box" aria-label="Rows to tick">
        {found.slice(0, listed).map((row) => (
          <li key={row.row}>
            <Checkbox label={summary(row)} checked={value.has(row.row)} onChange={() => toggle(row.row)} />
          </li>
        ))}
      </ul>
      {found.length > listed ? (
        <Button variant="secondary" size="sm" onClick={() => setListed((count) => count + LISTED)}>
          {`Show ${Math.min(LISTED, found.length - listed)} more rows`}
        </Button>
      ) : null}
    </div>
  );
}

/** Which rows of the source are in the table: all of them, a range, ticked ones, or those that have some words in a column. */
export function RowChoices({ columns, rows, total, value, onChange }: RowChoicesProps) {
  const switchTo = (mode: Mode) => {
    if (mode === value.mode) return;
    if (mode === 'all') onChange({ mode });
    else if (mode === 'range') onChange({ mode, from: 1, to: Math.min(Math.max(total, 1), MAX_TABLE_ROWS) });
    else if (mode === 'ticked') onChange({ mode, rows: new Set() });
    else onChange({ mode, column: columns[0] ?? '', words: '' });
  };

  return (
    <div className="table-choices">
      <RadioGroup<Mode>
        legend="Rows"
        value={value.mode}
        onChange={switchTo}
        options={[
          { value: 'all', label: `All ${total} rows` },
          { value: 'range', label: 'A range of rows' },
          { value: 'ticked', label: 'Rows I tick' },
          { value: 'contains', label: 'Rows with certain words in a column' },
        ]}
      />
      {value.mode === 'range' ? (
        <div className="table-rows__range">
          <TextField
            label="From row"
            type="number"
            size="md"
            min={1}
            max={total}
            value={value.from}
            onChange={(event) => onChange({ ...value, from: Number(event.target.value) })}
          />
          <TextField
            label="To row"
            type="number"
            size="md"
            min={1}
            max={total}
            value={value.to}
            onChange={(event) => onChange({ ...value, to: Number(event.target.value) })}
          />
        </div>
      ) : null}
      {value.mode === 'ticked' ? <Ticked rows={rows} value={value.rows} onChange={(ticked) => onChange({ mode: 'ticked', rows: ticked })} /> : null}
      {value.mode === 'contains' ? (
        <div className="table-rows__range">
          <Select
            label="Column"
            size="md"
            value={value.column}
            onChange={(event) => onChange({ ...value, column: event.target.value })}
            options={columns.map((name) => ({ value: name, label: name }))}
          />
          <TextField label="Contains" size="md" value={value.words} onChange={(event) => onChange({ ...value, words: event.target.value })} hint="Capital letters do not matter." />
        </div>
      ) : null}
    </div>
  );
}
