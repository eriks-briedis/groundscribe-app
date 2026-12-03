import { useEffect, useState } from 'react';

import { ApiError } from '@/api/client';
import type { Source } from '@/api/sources';
import { listSourceTables } from '@/api/tables';
import { useResource } from '@/app/resource';
import { tableJSON, type NodeJSON } from '@/editor';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';
import { RadioGroup } from '@/ui/Radio';
import { Select } from '@/ui/Select';
import { Spinner } from '@/ui/Spinner';
import { Table } from '@/ui/Table';

import { ColumnChoices } from './ColumnChoices';
import { RowChoices } from './RowChoices';
import { chosenColumns, chosenRows, plannedTable, refusalOf, startingChoice, type Sorting, type TableChoice } from './tablePlan';
import { useSourceTableRows, type SourceTableRows } from './useSourceTableRows';

import './tables.css';

/** How many rows of the table the preview shows. */
const PREVIEWED = 8;

interface TableFromSourceDialogProps {
  projectId: string;
  /** The sources to choose from: those that may have tables. With one, there is nothing to choose. */
  sources: readonly Source[];
  /** What is chosen when the dialog opens: the first source and its first table, unless this says. */
  initial?: { sourceId: string; tableIndex: number | null };
  /** Puts the table in the article, or throws the server's refusal, which the dialog says. */
  onInsert: (table: NodeJSON) => Promise<void>;
  onClose: () => void;
}

const count = (value: number, one: string, many: string) => `${value.toLocaleString('en')} ${value === 1 ? one : many}`;

/** What choosing is about, once the rows are in: the arrangement, the sort and the preview. */
function Arrangement({ read, choice, onChange }: { read: SourceTableRows; choice: TableChoice; onChange: (choice: TableChoice) => void }) {
  const columns = chosenColumns(choice);
  const sorting = (sort: Sorting | null) => onChange({ ...choice, sort });
  const planned = plannedTable(read.rows, read.columns, choice);
  const refusal = refusalOf(columns.length, planned.rows.length);

  return (
    <>
      <ColumnChoices columns={choice.columns} onChange={(next) => onChange({ ...choice, columns: next, sort: next.some(({ name, chosen }) => chosen && name === choice.sort?.column) ? choice.sort : null })} />
      <RowChoices columns={read.columns} rows={read.rows} total={read.total} value={choice.rows} onChange={(rows) => onChange({ ...choice, rows })} />
      <div className="table-choices">
        <Select
          label="Sort by"
          size="md"
          value={choice.sort?.column ?? ''}
          onChange={(event) => sorting(event.target.value === '' ? null : { column: event.target.value, direction: choice.sort?.direction ?? 'ascending' })}
        >
          <option value="">The order of the source</option>
          {columns.map(({ name }) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </Select>
        {choice.sort ? (
          <RadioGroup
            legend="Order"
            value={choice.sort.direction}
            onChange={(direction) => sorting({ column: choice.sort?.column ?? '', direction })}
            options={[
              { value: 'ascending', label: 'Smallest or first at the top' },
              { value: 'descending', label: 'Largest or last at the top' },
            ]}
            hint="Numbers are sorted as numbers when every value is one."
          />
        ) : null}
      </div>
      <section className="table-preview" aria-label="Preview">
        <p className="table-choices__summary" role="status">
          {`The table has ${count(planned.rows.length, 'row', 'rows')} and ${count(columns.length, 'column', 'columns')}.`}
        </p>
        {refusal ? <Banner tone="warning">{refusal}</Banner> : null}
        {columns.length > 0 ? (
          <Table caption="Preview of the table" minWidth={0}>
            <thead>
              <tr>
                {planned.header.map((heading, place) => (
                  <th key={`${columns[place]?.name ?? place}`} scope="col">
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {planned.rows.slice(0, PREVIEWED).map((cells, place) => (
                <tr key={planned.origin.rows[place]}>
                  {cells.map((value, column) => (
                    <td key={`${columns[column]?.name ?? column}`}>{value}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </Table>
        ) : null}
        {planned.rows.length > PREVIEWED ? <p className="muted">{`${count(planned.rows.length - PREVIEWED, 'more row', 'more rows')} not shown here.`}</p> : null}
      </section>
    </>
  );
}

/** Choosing a table of a source, and which of its columns and rows are in it: the one dialog for the editor and the Sources page. */
export function TableFromSourceDialog({ projectId, sources, initial, onInsert, onClose }: TableFromSourceDialogProps) {
  const [chosenSource, setChosenSource] = useState<string | null>(initial?.sourceId ?? null);
  const [asked, setAsked] = useState<number | null>(initial?.tableIndex ?? null);
  const sourceId = chosenSource ?? sources[0]?.id ?? '';
  const listed = useResource(() => (sourceId === '' ? Promise.resolve([]) : listSourceTables(projectId, sourceId)), [projectId, sourceId]);
  const tables = listed.loading ? [] : (listed.data ?? []);
  // The table asked for, or else the first the source has.
  const index = tables.find((table) => table.index === asked)?.index ?? tables[0]?.index ?? null;
  const read = useSourceTableRows(projectId, sourceId, index);
  const [choice, setChoice] = useState<TableChoice | null>(null);
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const firstPageRead = read.columns.length > 0;

  // The choice is of one table: it starts again with another, once the columns of that one are known.
  useEffect(() => {
    setChoice(firstPageRead ? startingChoice(read.columns) : null);
  }, [firstPageRead, sourceId, index]);

  const reason = choice ? refusalOf(chosenColumns(choice).length, chosenRows(read.rows, read.columns, choice).length) : null;
  const source = sources.find((candidate) => candidate.id === sourceId);

  const insert = async () => {
    if (!choice || !source || index === null) return;
    const planned = plannedTable(read.rows, read.columns, choice);
    setSending(true);
    setRefusal(null);
    try {
      await onInsert(tableJSON({ header: planned.header, rows: planned.rows, origin: { sourceId, sourceRevision: read.revision, table: index, ...planned.origin } }));
      onClose();
    } catch (failure) {
      setRefusal(failure instanceof ApiError ? failure.detail : String(failure));
      setSending(false);
    }
  };

  const chooseSource = (id: string) => {
    setChosenSource(id);
    setAsked(null);
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title="Table from a source"
      description="Choose which columns and rows of the source go in the table. The values are copied as they are, and the table remembers where they came from."
      width={920}
      scrollBody
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={choice === null || read.loading || read.error !== null || reason !== null} aria-disabled={sending} onClick={() => void insert()}>
            Insert table
          </Button>
        </>
      }
    >
      <div className="table-dialog">
        {sources.length > 1 ? (
          <Select label="Source" size="md" value={sourceId} onChange={(event) => chooseSource(event.target.value)} options={sources.map(({ id, name }) => ({ value: id, label: name }))} />
        ) : null}
        {tables.length > 1 ? (
          <Select
            label="Table"
            size="md"
            value={String(index)}
            onChange={(event) => setAsked(Number(event.target.value))}
            options={tables.map((table) => ({ value: String(table.index), label: `${table.label} (${count(table.row_count, 'row', 'rows')})` }))}
          />
        ) : null}
        {listed.error !== null ? (
          <Banner tone="error" actions={<Button variant="secondary" onClick={listed.reload}>Try again</Button>}>
            {listed.error}
          </Banner>
        ) : null}
        {sources.length === 0 ? <p className="muted">None of the sources has a table to choose from. A CSV or TSV file has one, and so has a Markdown file with a table in it. Add one on the Sources page.</p> : null}
        {sources.length > 0 && listed.error === null && !listed.loading && tables.length === 0 ? <p className="muted">This source has no tables to choose from.</p> : null}
        {listed.loading ? <Spinner label="Looking for tables" showLabel /> : null}
        {read.error !== null ? (
          <Banner tone="error" actions={<Button variant="secondary" onClick={read.retry}>Try again</Button>}>
            {read.error}
          </Banner>
        ) : null}
        {read.loading && index !== null ? (
          <Spinner label={firstPageRead ? `Reading the rows: ${read.rows.length.toLocaleString('en')} of ${read.total.toLocaleString('en')}` : 'Reading the table'} showLabel />
        ) : null}
        {choice ? <Arrangement read={read} choice={choice} onChange={setChoice} /> : null}
        {refusal !== null ? <Banner tone="error">{refusal}</Banner> : null}
      </div>
    </Dialog>
  );
}
