import { useEffect, useRef, useState } from 'react';

import { Checkbox } from '@/ui/Checkbox';
import { IconButton } from '@/ui/IconButton';
import { TextField } from '@/ui/TextField';
import { MAX_TABLE_COLUMNS } from '@/editor';

import type { ColumnChoice } from './tablePlan';

interface ColumnChoicesProps {
  columns: readonly ColumnChoice[];
  onChange: (columns: ColumnChoice[]) => void;
}

type Step = -1 | 1;

/** The columns of the source: which are in the table, in which order, and what each heading says. */
export function ColumnChoices({ columns, onChange }: ColumnChoicesProps) {
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const moved = useRef<{ name: string; step: Step } | null>(null);
  const [said, setSaid] = useState('');
  const buttonRef = (name: string, step: Step) => (node: HTMLButtonElement | null) => {
    if (node) buttons.current.set(`${name}:${step}`, node);
    else buttons.current.delete(`${name}:${step}`);
  };
  const change = (index: number, changes: Partial<ColumnChoice>) =>
    onChange(columns.map((column, place) => (place === index ? { ...column, ...changes } : column)));
  /** The place of the chosen column nearest to this one in that direction, which is what it changes places with: the columns left out have no place in the table. */
  const neighbour = (index: number, step: Step) => {
    for (let place = index + step; place >= 0 && place < columns.length; place += step) if (columns[place]?.chosen) return place;
    return null;
  };
  const move = (index: number, step: Step) => {
    const target = neighbour(index, step);
    if (target === null) return;
    const reordered = [...columns];
    const [column] = reordered.splice(index, 1);
    if (!column) return;
    reordered.splice(target, 0, column);
    moved.current = { name: column.name, step };
    setSaid(`${column.name} moved ${step === -1 ? 'up' : 'down'}: ${reordered.filter((each) => each.chosen).findIndex((each) => each.name === column.name) + 1} of ${reordered.filter((each) => each.chosen).length}.`);
    onChange(reordered);
  };
  // A button that has reached the end of the list is disabled, which would drop the focus: it goes to the one for the other way.
  useEffect(() => {
    if (!moved.current) return;
    const { name, step } = moved.current;
    moved.current = null;
    const same = buttons.current.get(`${name}:${step}`);
    (same && !same.disabled ? same : buttons.current.get(`${name}:${-step}`))?.focus();
  }, [columns]);
  const chosen = columns.filter((column) => column.chosen).length;

  return (
    <fieldset className="table-choices">
      <legend className="table-choices__legend">Columns</legend>
      <p className="table-choices__summary">
        {`${chosen} of ${columns.length} chosen. A table holds up to ${MAX_TABLE_COLUMNS}. The table has them in this order.`}
      </p>
      <ul className="table-columns scroll-box">
        {columns.map((column, index) => (
          <li key={column.name} className="table-columns__item">
            <Checkbox label={column.name} checked={column.chosen} onChange={(event) => change(index, { chosen: event.target.checked })} />
            <TextField
              className="table-columns__heading"
              size="md"
              label={<span className="visually-hidden">{`Heading for ${column.name}`}</span>}
              value={column.heading}
              disabled={!column.chosen}
              onChange={(event) => change(index, { heading: event.target.value })}
            />
            <span className="table-columns__move">
              <IconButton ref={buttonRef(column.name, -1)} icon="arrow-up" label={`Move ${column.name} up`} size="md" disabled={!column.chosen || neighbour(index, -1) === null} onClick={() => move(index, -1)} />
              <IconButton ref={buttonRef(column.name, 1)} icon="arrow-down" label={`Move ${column.name} down`} size="md" disabled={!column.chosen || neighbour(index, 1) === null} onClick={() => move(index, 1)} />
            </span>
          </li>
        ))}
      </ul>
      <p className="visually-hidden" role="status">
        {said}
      </p>
    </fieldset>
  );
}
