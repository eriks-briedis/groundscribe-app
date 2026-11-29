import type { ReactNode } from 'react';

import { Button } from './Button';
import { Icon, type IconName } from './Icon';

import './Banner.css';

export type BannerTone = 'info' | 'warning' | 'error';

const TONE_ICON: Record<BannerTone, IconName> = {
  info: 'info',
  warning: 'warning',
  error: 'not-readable',
};

/**
 * Dismissing removes the button that was pressed, and focus left on a removed button falls to the top of the page.
 * The screen's main region takes it first, so that whatever `onDismiss` does with the focus has the last word.
 */
function dismiss(button: HTMLElement, onDismiss: () => void): void {
  const main = button.closest<HTMLElement>('main');
  if (main) {
    if (!main.hasAttribute('tabindex')) main.tabIndex = -1;
    main.focus();
  }
  onDismiss();
}

export interface BannerProps {
  tone?: BannerTone;
  /** A bold lead-in before the message. */
  title?: ReactNode;
  children: ReactNode;
  /** Buttons for what to do about it, in a row after the message. */
  actions?: ReactNode;
  /** Shows a Dismiss button that calls this. */
  onDismiss?: () => void;
  className?: string;
}

/**
 * A message across the top of a view.
 *
 * The tone is carried by the icon as well as the border colour. Errors are
 * announced at once; the other tones wait for the screen reader to be idle.
 */
export function Banner({ tone = 'info', title, children, actions, onDismiss, className }: BannerProps) {
  return (
    <div
      className={['banner', `banner--${tone}`, className ?? ''].filter(Boolean).join(' ')}
      role={tone === 'error' ? 'alert' : 'status'}
    >
      <Icon name={TONE_ICON[tone]} size={18} className="banner__icon" />
      <span className="banner__message">
        {title ? <strong className="banner__title">{title} </strong> : null}
        {children}
      </span>
      {actions ? <span className="banner__actions">{actions}</span> : null}
      {onDismiss ? (
        <Button size="sm" onClick={(event) => dismiss(event.currentTarget, onDismiss)}>
          Dismiss
        </Button>
      ) : null}
    </div>
  );
}
