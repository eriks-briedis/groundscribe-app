import type { ReactNode, SelectHTMLAttributes } from 'react';

import { Field, controlClassName, type ControlSize, type FieldLabelling } from './Field';

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps
  extends FieldLabelling,
    Omit<SelectHTMLAttributes<HTMLSelectElement>, 'size' | 'children'> {
  size?: ControlSize;
  /** The choices. Pass `children` instead for option groups. */
  options?: readonly SelectOption[];
  children?: ReactNode;
}

/** A native select with its label: the platform's own picker, keyboard and all. */
export function Select({
  label,
  hint,
  error,
  optional,
  size,
  options,
  children,
  id,
  className,
  ...select
}: SelectProps) {
  return (
    <Field label={label} hint={hint} error={error} optional={optional} id={id} className={className}>
      {(control) => (
        <select className={controlClassName(size)} {...select} {...control}>
          {options?.map((option) => (
            <option key={option.value} value={option.value} disabled={option.disabled}>
              {option.label}
            </option>
          ))}
          {children}
        </select>
      )}
    </Field>
  );
}
