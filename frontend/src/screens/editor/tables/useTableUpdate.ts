import { useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { ApiError } from '@/api/client';
import { getFreshTable, type FreshTable } from '@/api/tables';
import type { EditorHandle } from '@/editor';

import type { ArticleTables } from './useArticleTables';

/** What the writer is asked to agree to before a table is brought up to date. */
export interface TableUpdateAsk {
  tableId: string;
  fresh: FreshTable;
  /** How many cells would take another text. */
  changing: number;
  /** Of those, how many were changed by hand since they were copied, and are replaced. */
  byHand: number;
  /** A row or column the table took is gone from the source: its cells stay as they are. */
  gone: boolean;
}

export interface TableUpdating {
  /** The question, while the writer has not answered it. */
  asking: TableUpdateAsk | null;
  /** Why nothing happened, until the next attempt. */
  problem: string | null;
  /** Reads what the source says now and asks whether the table is brought up to date. */
  start: (tableId: string) => Promise<void>;
  /** Does it, as one undoable change. Throws a sentence when the table is no longer in the article. */
  confirm: () => Promise<void>;
  cancel: () => void;
  dismissProblem: () => void;
}

const describeProblem = (failure: unknown) => (failure instanceof ApiError ? failure.detail : 'The table could not be brought up to date. Try again.');

/** "Update from source": never by itself, and never before the writer has been told which cells change and that hand edits are replaced. */
export function useTableUpdate(article: ArticleRef, editor: RefObject<EditorHandle | null>, tables: ArticleTables): TableUpdating {
  const [asking, setAsking] = useState<TableUpdateAsk | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const start = async (tableId: string) => {
    setProblem(null);
    try {
      const fresh = await getFreshTable(article, tableId);
      const plan = editor.current?.planTableUpdate(tableId, fresh);
      if (!plan) {
        setProblem('This table is not in the article any more, or is not linked to a source.');
        return;
      }
      const link = tables.links.find((candidate) => candidate.table_id === tableId);
      // The server counted the cells changed by hand in the saved table, which may have lost rows or columns since: they are matched by the source's row number and column name.
      const byHand = plan.cells.filter(({ sourceRow, sourceColumn }) => link?.changed_by_hand.some((place) => link.rows[place.row_index] === sourceRow && link.columns[place.column_index] === sourceColumn)).length;
      setAsking({ tableId, fresh, changing: plan.cells.length, byHand, gone: (link?.missing_rows.length ?? 0) + (link?.missing_columns.length ?? 0) > 0 });
    } catch (failure) {
      setProblem(describeProblem(failure));
    }
  };

  const confirm = async () => {
    if (!asking) return;
    if (!editor.current?.updateTable(asking.tableId, asking.fresh)) throw new ApiError(409, 'This table is not in the article any more.');
    setAsking(null);
  };

  return { asking, problem, start, confirm, cancel: () => setAsking(null), dismissProblem: () => setProblem(null) };
}
