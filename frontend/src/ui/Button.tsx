/**
 * The one button.
 *
 * Five looks, as the mock-ups use them:
 * - `primary`: the main action of a view (filled pine).
 * - `outline`: a second action of equal standing ("Test connection", "Open").
 * - `secondary`: an ordinary action (neutral outline).
 * - `quiet`: toolbar and row actions (faint outline, regular weight).
 * - `danger`: an action that ends or removes something.
 *
 * Given `href` it renders a link that looks the same, because half the buttons
 * in the design are navigation.
 *
 * `disabled` is for an action that is not available. For one that is only
 * waiting on its own request, pass `aria-disabled`: the button looks and is
 * announced as unavailable and ignores clicks, but keeps the focus, so the
 * keyboard does not lose its place and a dialog's Escape and Tab keep working.
 */
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode, Ref } from 'react';

import { Link } from '@/app/router';

import './Button.css';

export type ButtonVariant = 'primary' | 'outline' | 'secondary' | 'quiet' | 'danger';
export type ButtonSize = 'sm' | 'md' | 'lg' | 'xl';

interface CommonProps {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Fill the width of the container. */
  block?: boolean;
  children: ReactNode;
  className?: string;
}

export type ButtonAsButtonProps = CommonProps &
  Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'className' | 'children'> & {
    href?: undefined;
    /** For moving focus to the button, for example after the field that replaced it closes. */
    ref?: Ref<HTMLButtonElement>;
  };

export type ButtonAsLinkProps = CommonProps &
  Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'className' | 'children' | 'href'> & {
    href: string;
    ref?: Ref<HTMLAnchorElement>;
  };

export type ButtonProps = ButtonAsButtonProps | ButtonAsLinkProps;

export function buttonClassName(
  variant: ButtonVariant = 'secondary',
  size: ButtonSize = 'md',
  block = false,
  extra?: string,
): string {
  return ['button', `button--${variant}`, `button--${size}`, block ? 'button--block' : '', extra ?? '']
    .filter(Boolean)
    .join(' ');
}

export function Button(props: ButtonProps) {
  const { variant, size, block, className, children, ...rest } = props;
  const classes = buttonClassName(variant, size, block, className);

  if (rest.href !== undefined) {
    const { href, ...anchor } = rest;
    return (
      <Link to={href} className={classes} {...anchor}>
        {children}
      </Link>
    );
  }

  const { type = 'button', onClick, ...button } = rest as ButtonHTMLAttributes<HTMLButtonElement>;
  const waiting = button['aria-disabled'] === true || button['aria-disabled'] === 'true';
  return (
    // Prevented rather than dropped, so a waiting submit button does not submit its form either.
    <button type={type} className={classes} onClick={waiting ? (event) => event.preventDefault() : onClick} {...button}>
      {children}
    </button>
  );
}
