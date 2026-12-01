import type { Editor } from '@tiptap/core';
import { useCallback, useEffect, useRef, useState, type ButtonHTMLAttributes, type KeyboardEvent } from 'react';

import { buttonClassName } from '@/ui/Button';
import { useDismiss } from '@/ui/useDismiss';

import type { Alignment } from '../schema/table';
import { addColumn, addRow, alignColumn, deleteColumn, deleteRow, deleteTable, insertTable, type TableControls } from '../tableCommands';
import { emptyTableJSON } from '../tableDocument';

export interface TableMenuProps {
  editor: Editor;
  /** What can be done to the table the caret is in, or `null` when it is not in one. */
  controls: TableControls | null;
  /** Without it the menu has no way to choose a table from a source. */
  onRequestSourceTable?: () => void;
  /** Roving-focus attributes from the toolbar. */
  itemProps: ButtonHTMLAttributes<HTMLButtonElement>;
}

interface Entry {
  id: string;
  label: string;
  /** Items that go together; a line is drawn where the group changes. */
  group: 'insert' | 'row' | 'column' | 'align' | 'table';
  run: () => void;
  disabled?: boolean;
  /** An alignment is one of a set, and the column's is marked. */
  checked?: boolean;
  /** Why it is not available, or what it does besides. */
  title?: string;
}

const ALIGNMENTS: readonly { alignment: Alignment; label: string }[] = [
  { alignment: 'left', label: 'Align column left' },
  { alignment: 'center', label: 'Align column centre' },
  { alignment: 'right', label: 'Align column right' },
];

const ENDS_THE_LINK = 'Ends the link to the source.';

function entries(editor: Editor, controls: TableControls | null, onRequestSourceTable: (() => void) | undefined): Entry[] {
  const insert: Entry[] = [
    { id: 'empty', label: 'Empty table, 3 by 3', group: 'insert', run: () => insertTable(editor, emptyTableJSON()) },
    ...(onRequestSourceTable ? [{ id: 'source', label: 'From a source…', group: 'insert' as const, run: onRequestSourceTable }] : []),
  ];
  if (!controls) return insert;
  const ends = controls.linked ? ENDS_THE_LINK : undefined;
  return [
    ...insert,
    { id: 'row-before', label: 'Add row above', group: 'row', run: () => addRow(editor, 'before'), disabled: !controls.canAddRowBefore, title: ends },
    { id: 'row-after', label: 'Add row below', group: 'row', run: () => addRow(editor, 'after'), disabled: !controls.canAddRowAfter, title: ends },
    { id: 'row-delete', label: 'Delete row', group: 'row', run: () => deleteRow(editor), disabled: !controls.canDeleteRow },
    { id: 'column-before', label: 'Add column left', group: 'column', run: () => addColumn(editor, 'before'), disabled: !controls.canAddColumn, title: ends },
    { id: 'column-after', label: 'Add column right', group: 'column', run: () => addColumn(editor, 'after'), disabled: !controls.canAddColumn, title: ends },
    { id: 'column-delete', label: 'Delete column', group: 'column', run: () => deleteColumn(editor), disabled: !controls.canDeleteColumn },
    ...ALIGNMENTS.map(({ alignment, label }): Entry => ({ id: alignment, label, group: 'align', run: () => alignColumn(editor, alignment), checked: controls.alignment === alignment })),
    { id: 'table-delete', label: 'Delete table', group: 'table', run: () => deleteTable(editor) },
  ];
}

/**
 * The Table button of the toolbar and its menu: put a table in the article, and, with the caret in one, add
 * and delete its rows and columns, align a column, or delete it.
 */
export function TableMenu({ editor, controls, onRequestSourceTable, itemProps }: TableMenuProps) {
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLSpanElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(container, open, close);

  const items = () => [...(container.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]:not(:disabled)') ?? [])];

  useEffect(() => {
    if (open) items()[0]?.focus();
  }, [open]);

  const onTriggerKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'ArrowDown') return;
    event.preventDefault();
    setOpen(true);
  };

  const onMenuKeyDown = (event: KeyboardEvent) => {
    const all = items();
    const at = all.indexOf(document.activeElement as HTMLElement);
    const targets: Record<string, number> = {
      ArrowDown: (at + 1) % all.length,
      ArrowUp: (at - 1 + all.length) % all.length,
      Home: 0,
      End: all.length - 1,
    };
    const target = targets[event.key];
    if (target !== undefined) {
      event.preventDefault();
      all[target]?.focus();
    } else if (event.key === 'Escape' || event.key === 'Tab') {
      event.preventDefault();
      setOpen(false);
      trigger.current?.focus();
    }
  };

  const choose = (entry: Entry) => {
    setOpen(false);
    entry.run();
    editor.commands.focus();
  };

  const listed = entries(editor, controls, onRequestSourceTable);
  return (
    <span className="editor-toolbar__anchor" ref={container}>
      <button
        {...itemProps}
        ref={trigger}
        type="button"
        className={buttonClassName('quiet', 'sm', false, 'editor-toolbar__button editor-toolbar__button--menu')}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((wasOpen) => !wasOpen)}
        onKeyDown={onTriggerKeyDown}
      >
        Table
      </button>
      {open ? (
        <div className="editor-menu" role="menu" aria-label="Table" onKeyDown={onMenuKeyDown}>
          {listed.map((entry, index) => (
            <button
              key={entry.id}
              type="button"
              role={entry.checked === undefined ? 'menuitem' : 'menuitemradio'}
              aria-checked={entry.checked}
              disabled={entry.disabled}
              title={entry.title}
              tabIndex={-1}
              className={['editor-menu__item', listed[index - 1]?.group === entry.group || index === 0 ? '' : 'editor-menu__item--grouped'].filter(Boolean).join(' ')}
              // Keeps the selection in the article while the menu is used with the pointer.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(entry)}
            >
              {entry.label}
            </button>
          ))}
        </div>
      ) : null}
    </span>
  );
}
