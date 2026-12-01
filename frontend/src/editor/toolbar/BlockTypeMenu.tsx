import { useCallback, useEffect, useRef, useState, type ButtonHTMLAttributes, type KeyboardEvent } from 'react';

import { buttonClassName } from '@/ui/Button';
import { useDismiss } from '@/ui/useDismiss';

import { BLOCK_TYPES, type BlockType } from './formatting';

export interface BlockTypeMenuProps {
  value: BlockType;
  onSelect: (type: BlockType) => void;
  /** Roving-focus attributes from the toolbar. */
  itemProps: ButtonHTMLAttributes<HTMLButtonElement>;
  /** For where the block cannot change type: in a table cell. */
  disabled?: boolean;
}

/** The block type control: a button showing the current type, opening a menu of the four. */
export function BlockTypeMenu({ value, onSelect, itemProps, disabled = false }: BlockTypeMenuProps) {
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLSpanElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(container, open, close);

  const current = BLOCK_TYPES.find(({ type }) => type === value) ?? BLOCK_TYPES[0];
  const items = () => [...(container.current?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])];

  useEffect(() => {
    if (open) container.current?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus();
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

  return (
    <span className="editor-toolbar__anchor" ref={container}>
      <button
        {...itemProps}
        ref={trigger}
        type="button"
        className={buttonClassName('quiet', 'sm', false, 'editor-toolbar__button editor-toolbar__button--menu')}
        aria-label={`Block type: ${current?.label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((wasOpen) => !wasOpen)}
        onKeyDown={onTriggerKeyDown}
      >
        {current?.label}
      </button>
      {open ? (
        <div className="editor-menu" role="menu" aria-label="Block type" onKeyDown={onMenuKeyDown}>
          {BLOCK_TYPES.map(({ type, label }) => (
            <button
              key={type}
              type="button"
              role="menuitemradio"
              aria-checked={type === value}
              tabIndex={-1}
              className="editor-menu__item"
              // Keeps the selection in the article while the menu is used with the pointer.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                setOpen(false);
                onSelect(type);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      ) : null}
    </span>
  );
}
