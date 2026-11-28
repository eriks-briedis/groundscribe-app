import type { InputHTMLAttributes } from 'react';

import { Field, controlClassName, type ControlSize, type FieldLabelling } from './Field';

export interface TextFieldProps
  extends FieldLabelling,
    Omit<InputHTMLAttributes<HTMLInputElement>, 'size' | 'children'> {
  /** `md` is 42px tall, `lg` 44px (sign-in and setup forms). */
  size?: ControlSize;
  /** Monospace, for URLs, identifiers and locators. */
  mono?: boolean;
}

/** A single-line text input with its label. */
export function TextField({
  label,
  hint,
  error,
  optional,
  size,
  mono,
  id,
  className,
  type = 'text',
  ...input
}: TextFieldProps) {
  return (
    <Field label={label} hint={hint} error={error} optional={optional} id={id} className={className}>
      {(control) => (
        <input type={type} className={controlClassName(size, mono)} {...input} {...control} />
      )}
    </Field>
  );
}
