import { ConfirmDialog } from '../../shared/ConfirmDialog';

import type { TableUpdateAsk, TableUpdating } from './useTableUpdate';

const cells = (count: number) => `${count} ${count === 1 ? 'cell' : 'cells'}`;

/** What the writer is told before the table is changed: how many cells, and that hand edits are replaced. */
export function consequenceOf({ changing, byHand, gone }: TableUpdateAsk): string {
  const says = gone ? 'the cells the source still has already say what it says' : 'the table already says what the source says';
  const sentences = [changing === 0 ? `No cell changes: ${says}. It will count as up to date.` : `${cells(changing)} will change to what the source says now.`];
  if (byHand > 0) sentences.push(`${byHand === 1 ? '1 of them was' : `${byHand} of them were`} edited by hand, and ${byHand === 1 ? 'that edit is' : 'those edits are'} replaced.`);
  if (gone) sentences.push('Rows or columns that are gone from the source stay as they are.');
  if (changing > 0) sentences.push('You can undo this.');
  return sentences.join(' ');
}

/** Asks before a table is brought up to date from its source. */
export function UpdateTableDialog({ updating }: { updating: TableUpdating }) {
  const { asking } = updating;
  if (!asking) return null;
  return (
    <ConfirmDialog
      title="Update this table from its source?"
      consequence={consequenceOf(asking)}
      confirmLabel="Update table"
      onConfirm={updating.confirm}
      onClose={updating.cancel}
    />
  );
}
