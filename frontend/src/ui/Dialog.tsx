/**
 * A modal dialog.
 *
 * What makes it modal, and what each piece is for:
 * - `role="dialog"` with `aria-modal` and a title it is labelled by, so it is
 *   announced as a dialog with a name;
 * - focus moves in when it opens, cannot Tab out while it is open, and goes
 *   back to where it was when it closes, or to the labelled region that held
 *   it when what opened the dialog has gone (a button that the action replaced);
 * - Escape and a click on the backdrop close it;
 * - the page behind does not scroll.
 *
 * Built by hand rather than on `<dialog>.showModal()`, whose focus handling is
 * still uneven across browsers and absent from the test environment.
 */
import {
  useEffect,
  useId,
  useRef,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from 'react';
import { createPortal } from 'react-dom';

import { IconButton } from './IconButton';

import './Dialog.css';

const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

/** Where focus goes back to: the element it was on, or, if the action removed that, the nearest labelled region around it. */
function returnFocus(previous: HTMLElement | null, region: HTMLElement | null): void {
  const target = previous?.isConnected ? previous : region?.isConnected ? region : null;
  if (!target) return;
  if (target !== previous && !target.hasAttribute('tabindex')) target.tabIndex = -1;
  target.focus();
}

function focusable(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE));
}

export interface DialogProps {
  open: boolean;
  /** Called on Escape, on a backdrop click, and by whatever buttons the caller wires to it. */
  onClose: () => void;
  /** The dialog's name. Rendered as its heading. */
  title: ReactNode;
  /** Announced after the title when the dialog opens. */
  description?: ReactNode;
  children: ReactNode;
  /** The action row, right-aligned: usually Cancel and one primary button. */
  footer?: ReactNode;
  /** Maximum width in CSS pixels, or `full` to fill the window, as a phone's screen is filled. */
  width?: number | 'full';
  /** For a dialog that can be taller than the window: the title and the buttons stay in view and the body scrolls between them. */
  scrollBody?: boolean;
  /** A Close button beside the title, for a dialog that has no button of its own to end it: a phone has no Escape key. */
  closeButton?: boolean;
  /** For a dialog that is laid out differently from the rest, such as one that fills a phone's screen. */
  className?: string;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  width = 660,
  scrollBody = false,
  closeButton = false,
  className,
}: DialogProps) {
  const titleId = useId();
  const descriptionId = useId();
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const region = previous?.parentElement?.closest<HTMLElement>('[aria-label], [aria-labelledby], main') ?? null;
    const node = panel.current;
    const target = (node ? focusable(node)[0] : undefined) ?? node;
    target?.focus();

    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = overflow;
      returnFocus(previous, region);
    };
  }, [open]);

  if (!open) return null;

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key !== 'Tab' || !panel.current) return;

    const items = focusable(panel.current);
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) {
      event.preventDefault();
      panel.current.focus();
      return;
    }
    const active = document.activeElement;
    if (event.shiftKey && (active === first || active === panel.current)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const handleBackdrop = (event: MouseEvent<HTMLDivElement>) => {
    if (event.target === event.currentTarget) onClose();
  };

  return createPortal(
    <div className="dialog-backdrop" data-testid="dialog-backdrop" onMouseDown={handleBackdrop}>
      <div
        ref={panel}
        className={['dialog', width === 'full' ? 'dialog--full' : '', scrollBody ? 'dialog--bounded' : '', className ?? ''].filter(Boolean).join(' ')}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        tabIndex={-1}
        style={width === 'full' ? undefined : { maxWidth: width }}
        onKeyDown={handleKeyDown}
      >
        <div className="dialog__head">
          <h2 className="dialog__title" id={titleId}>
            {title}
          </h2>
          {closeButton ? <IconButton icon="close" label="Close" size="lg" onClick={onClose} /> : null}
        </div>
        {description ? (
          <p className="dialog__description" id={descriptionId}>
            {description}
          </p>
        ) : null}
        <div className={scrollBody ? 'dialog__body scroll-box' : 'dialog__body'}>{children}</div>
        {footer ? <div className="dialog__footer">{footer}</div> : null}
      </div>
    </div>,
    document.body,
  );
}
