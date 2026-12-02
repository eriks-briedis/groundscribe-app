/**
 * A menu of actions behind one button.
 *
 * The button names the menu (`label`) and says whether it is open. Opening it
 * puts focus on the first item; the arrow keys, Home and End move between
 * items, Escape closes it and gives focus back to the button, and so does a
 * click elsewhere. Choosing an item closes the menu first and then acts, so a
 * dialog the action opens returns focus to the button when it closes.
 *
 * An item is an action (`onSelect`) or a link (`href`), which the browser
 * follows itself. It can say that it is the screen the person is on
 * (`current`) or the chosen one of several (`checked`), and a change of
 * `group` between neighbours draws a line between them.
 */
import { Fragment, useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';

import { buttonClassName } from './Button';
import { Icon } from './Icon';
import { useDismiss } from './useDismiss';

import './Menu.css';

interface ItemBase {
  /** Identifies the item among its siblings. */
  id: string;
  label: string;
  /** Styled as an action that removes something. */
  danger?: boolean;
  /** The page the person is on, marked so that it is not offered as somewhere to go. */
  current?: boolean;
  /** One of a set of choices, such as a theme: marked when it is the one in force. */
  checked?: boolean;
  /** Items of one group sit together; a line is drawn where the group changes. */
  group?: string;
}

export type MenuItem = ItemBase & ({ onSelect: () => void; href?: undefined } | { href: string; onSelect?: undefined });

export interface MenuProps {
  /** The accessible name of the button, and of the menu it opens. */
  label: string;
  items: readonly MenuItem[];
  /** What the button shows; it is hidden from assistive technology, which hears `label`. */
  glyph?: string;
  className?: string;
  /** Called each time the menu is opened, for a list that may have changed since it was drawn. */
  onOpen?: () => void;
}

export function Menu({ label, items, glyph = '⋯', className, onOpen }: MenuProps) {
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLSpanElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menuId = useId();
  const close = useCallback(() => setOpen(false), []);
  useDismiss(container, open, close);

  const entries = () => [...(container.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])];

  useEffect(() => {
    if (!open) return;
    entries()[0]?.focus();
    onOpen?.();
  }, [open]);

  const closeAndReturn = () => {
    setOpen(false);
    trigger.current?.focus();
  };

  const onTriggerKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'ArrowDown' || open) return;
    event.preventDefault();
    setOpen(true);
  };

  const onMenuKeyDown = (event: KeyboardEvent) => {
    const all = entries();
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
      event.stopPropagation();
      closeAndReturn();
    }
  };

  const choose = (item: MenuItem) => {
    closeAndReturn();
    item.onSelect?.();
  };

  return (
    <span className={['menu', className ?? ''].filter(Boolean).join(' ')} ref={container}>
      <button
        ref={trigger}
        type="button"
        className={buttonClassName('quiet', 'sm', false, 'menu__trigger')}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((wasOpen) => !wasOpen)}
        onKeyDown={onTriggerKeyDown}
      >
        <span aria-hidden="true">{glyph}</span>
      </button>
      {open ? (
        <div id={menuId} className="menu__list" role="menu" aria-label={label} onKeyDown={onMenuKeyDown}>
          {items.map((item, at) => {
            const classes = ['menu__item', item.danger ? 'menu__item--danger' : ''].filter(Boolean).join(' ');
            const marked = item.current === true || item.checked === true;
            const content = (
              <>
                {item.label}
                {marked ? <Icon name="check" size={14} className="menu__mark" /> : null}
              </>
            );
            const separated = at > 0 && items[at - 1]?.group !== item.group;
            return (
              <Fragment key={item.id}>
                {separated ? <div role="separator" className="menu__separator" /> : null}
                {item.href !== undefined ? (
                  <a role="menuitem" tabIndex={-1} className={classes} href={item.href} aria-current={item.current ? 'page' : undefined} onClick={closeAndReturn}>
                    {content}
                  </a>
                ) : (
                  <button
                    type="button"
                    role={item.checked === undefined ? 'menuitem' : 'menuitemradio'}
                    aria-checked={item.checked}
                    aria-current={item.current ? 'page' : undefined}
                    tabIndex={-1}
                    className={classes}
                    onClick={() => choose(item)}
                  >
                    {content}
                  </button>
                )}
              </Fragment>
            );
          })}
        </div>
      ) : null}
    </span>
  );
}
