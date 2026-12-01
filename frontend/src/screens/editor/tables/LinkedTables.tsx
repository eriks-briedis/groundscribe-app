import type { TableLink } from '@/api/tables';
import { describeRows } from '@/editor';
import { Badge, type BadgeTone } from '@/ui/Badge';
import { Button } from '@/ui/Button';

import './linked-tables.css';

const STATES: Record<TableLink['state'], { word: string; tone: BadgeTone }> = {
  current: { word: 'Current', tone: 'neutral' },
  out_of_date: { word: 'Out of date', tone: 'recheck' },
  source_removed: { word: 'Source removed', tone: 'danger' },
};

interface LinkedTablesProps {
  links: readonly TableLink[];
  onShow: (tableId: string) => void;
  onUpdate: (tableId: string) => void;
}

/** The tables of the article that were copied from a source, with where each stands, beside the evidence of its claims. */
export function LinkedTables({ links, onShow, onUpdate }: LinkedTablesProps) {
  if (links.length === 0) return null;
  return (
    <section className="linked-tables" aria-labelledby="linked-tables-title">
      <h2 className="linked-tables__title" id="linked-tables-title">
        Tables from sources
      </h2>
      <p className="muted linked-tables__lead">Copied, not checked: the check of claims does not read the cells of a table.</p>
      <ul className="linked-tables__list">
        {links.map((link) => {
          const { word, tone } = STATES[link.state];
          const name = link.source_title ?? 'A removed source';
          const gone = link.missing_rows.length > 0 || link.missing_columns.length > 0;
          return (
            <li key={link.table_id} className="linked-tables__item">
              <span className="linked-tables__name">{`${name}, ${describeRows(link.rows)}`}</span>
              <Badge tone={tone} variant="outline">
                {word}
              </Badge>
              <span className="linked-tables__actions">
                <Button variant="quiet" size="sm" aria-label={`Show the table from ${name}, ${describeRows(link.rows)}`} onClick={() => onShow(link.table_id)}>
                  Show
                </Button>
                {link.state === 'out_of_date' ? (
                  <Button variant="secondary" size="sm" aria-label={`Update from source: ${name}, ${describeRows(link.rows)}`} onClick={() => onUpdate(link.table_id)}>
                    Update from source
                  </Button>
                ) : null}
              </span>
              {gone && link.state === 'current' ? <span className="muted linked-tables__note">Some rows or columns it took are gone from the source. It keeps what it has.</span> : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
