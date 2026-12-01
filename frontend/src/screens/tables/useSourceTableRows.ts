import { useCallback, useEffect, useState } from 'react';

import { ApiError } from '@/api/client';
import { getSourceTable, SOURCE_TABLE_PAGE_SIZE, type SourceRow } from '@/api/tables';

export interface SourceTableRows {
  /** The source's names of the columns, once the first page is read. */
  columns: readonly string[];
  /** The rows read so far, from the first. */
  rows: readonly SourceRow[];
  /** How many rows the table has, once the first page is read. */
  total: number;
  /** The ordinal of the source revision the rows are read from. */
  revision: number;
  /** Whether pages are still being read. */
  loading: boolean;
  /** Why reading stopped before the last row: then the rows are not all of the table, and are not to be built a table from. */
  error: string | null;
  /** Reads the table again from its first row, after an error. */
  retry: () => void;
}

type Reading = Omit<SourceTableRows, 'retry'>;

const WAITING: Reading = { columns: [], rows: [], total: 0, revision: 0, loading: true, error: null };
const IDLE: Reading = { ...WAITING, loading: false };

const REPLACED = 'The source was replaced while its rows were being read. Try again.';

/**
 * The rows of one table of a source, read a page at a time, or nothing for `null`. A choice of rows, a sort and a
 * search for words all need every row, and a source may have far more than a table can hold, so the pages are
 * read as far as the table goes and the dialog says how far that is. If a page cannot be read, or the source is
 * replaced between two pages (the pages then have different revisions), reading stops with an `error` that says so,
 * the rows read so far stay in `rows`, and `retry` reads again from the first row. What was read for another table,
 * or before a retry, is never shown.
 */
export function useSourceTableRows(projectId: string, sourceId: string, index: number | null): SourceTableRows {
  const [attempt, setAttempt] = useState(0);
  const key = index === null ? null : `${projectId}/${sourceId}/${index}/${attempt}`;
  const [read, setRead] = useState<{ key: string | null; rows: Reading }>({ key: null, rows: IDLE });
  const retry = useCallback(() => setAttempt((count) => count + 1), []);

  useEffect(() => {
    if (index === null) return undefined;
    let live = true;
    void (async () => {
      let rows: SourceRow[] = [];
      let revision: number | null = null;
      const stop = (error: string) => setRead((known) => ({ key, rows: { ...(known.key === key ? known.rows : WAITING), loading: false, error } }));
      try {
        for (;;) {
          const page = await getSourceTable(projectId, sourceId, index, { offset: rows.length, limit: SOURCE_TABLE_PAGE_SIZE });
          if (!live) return;
          if (revision !== null && page.revision !== revision) {
            stop(REPLACED);
            return;
          }
          revision = page.revision;
          rows = [...rows, ...page.rows];
          const done = rows.length >= page.row_count || page.rows.length === 0;
          setRead({ key, rows: { columns: page.columns, rows, total: page.row_count, revision: page.revision, loading: !done, error: null } });
          if (done) return;
        }
      } catch (failure) {
        if (live) stop(failure instanceof ApiError ? failure.detail : String(failure));
      }
    })();
    return () => {
      live = false;
    };
  }, [projectId, sourceId, index, key]);

  if (key === null) return { ...IDLE, retry };
  return { ...(read.key === key ? read.rows : WAITING), retry };
}
