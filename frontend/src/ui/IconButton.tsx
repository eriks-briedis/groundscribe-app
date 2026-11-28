/**
 * A square button that shows only an icon.
 *
 * `label` is required: it is the button's accessible name and its tooltip,
 * since the icon alone says nothing to a screen reader.
 */
import type { ButtonHTMLAttributes, Ref } from 'react';

import { buttonClassName, type ButtonSize, type ButtonVariant } from './Button';
import { Icon, type IconName } from './Icon';

export interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children' | 'aria-label'> {
  icon: IconName;
  label: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
  ref?: Ref<HTMLButtonElement>;
}

export function IconButton({
  icon,
  label,
  variant = 'quiet',
  size = 'md',
  className,
  type = 'button',
  title,
  ...rest
}: IconButtonProps) {
  const classes = buttonClassName(variant, size, false, ['icon-button', className].filter(Boolean).join(' '));
  return (
    <button type={type} className={classes} aria-label={label} title={title ?? label} {...rest}>
      <Icon name={icon} size={16} />
    </button>
  );
}
