import type { ReactNode } from 'react';

import './Table.css';

export interface TableProps {
  /** Names the table for assistive technology; not shown. */
  caption: string;
  /** Below this width the table scrolls sideways instead of squeezing. */
  minWidth?: number;
  /** `thead` and `tbody`, written as plain table markup. */
  children: ReactNode;
}

/**
 * The table style, on a card that scrolls sideways when it must.
 *
 * Rows and cells stay ordinary `tr`, `th` and `td`. Add `data-align="end"` to a
 * cell to right-align it and `data-muted` to a row to set it back.
 */
export function Table({ caption, minWidth = 660, children }: TableProps) {
  return (
    <div className="table-card" role="region" aria-label={caption} tabIndex={0}>
      <table className="table" style={{ minWidth }}>
        <caption className="visually-hidden">{caption}</caption>
        {children}
      </table>
    </div>
  );
}
