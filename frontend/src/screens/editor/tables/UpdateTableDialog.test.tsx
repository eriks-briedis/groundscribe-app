import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { freshTable } from '@/test/tables';

import { consequenceOf, UpdateTableDialog } from './UpdateTableDialog';
import type { TableUpdateAsk, TableUpdating } from './useTableUpdate';

const ask = (overrides: Partial<TableUpdateAsk> = {}): TableUpdateAsk => ({
  tableId: 't-1',
  fresh: freshTable(),
  changing: 3,
  byHand: 0,
  gone: false,
  ...overrides,
});

describe('what the writer is told before a table is updated', () => {
  it('says how many cells change, and that it can be undone', () => {
    expect(consequenceOf(ask({ changing: 1 }))).toBe('1 cell will change to what the source says now. You can undo this.');
    expect(consequenceOf(ask())).toBe('3 cells will change to what the source says now. You can undo this.');
  });

  it('says how many of them were edited by hand, and that those edits are replaced', () => {
    expect(consequenceOf(ask({ byHand: 1 }))).toContain('1 of them was edited by hand, and that edit is replaced.');
    expect(consequenceOf(ask({ byHand: 2 }))).toContain('2 of them were edited by hand, and those edits are replaced.');
  });

  it('says what stays when rows or columns are gone from the source', () => {
    expect(consequenceOf(ask({ gone: true }))).toContain('Rows or columns that are gone from the source stay as they are.');
  });

  it('says that nothing changes, and that the table will count as up to date, when it already says what the source does', () => {
    expect(consequenceOf(ask({ changing: 0 }))).toBe('No cell changes: the table already says what the source says. It will count as up to date.');
  });

  it('does not say the table says what the source says when rows or columns are gone: only the cells the source still has', () => {
    expect(consequenceOf(ask({ changing: 0, gone: true }))).toBe(
      'No cell changes: the cells the source still has already say what it says. It will count as up to date. Rows or columns that are gone from the source stay as they are.',
    );
  });
});

describe('<UpdateTableDialog>', () => {
  const updating = (asking: TableUpdateAsk | null): TableUpdating => ({
    asking,
    problem: null,
    start: vi.fn(),
    confirm: vi.fn(),
    cancel: vi.fn(),
    dismissProblem: vi.fn(),
  });

  it('is not there until there is a question', () => {
    render(<UpdateTableDialog updating={updating(null)} />);

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('asks, with the consequence as its description', () => {
    render(<UpdateTableDialog updating={updating(ask({ byHand: 1 }))} />);

    expect(screen.getByRole('dialog', { name: 'Update this table from its source?' })).toHaveAccessibleDescription(consequenceOf(ask({ byHand: 1 })));
    expect(screen.getByRole('button', { name: 'Update table' })).toBeInTheDocument();
  });
});
