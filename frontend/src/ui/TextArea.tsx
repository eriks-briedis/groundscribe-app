import type { TextareaHTMLAttributes } from 'react';

import { Field, controlClassName, type FieldLabelling } from './Field';

export interface TextAreaProps
  extends FieldLabelling,
    Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'children'> {}

/** A multi-line text input with its label. Resizes vertically. */
export function TextArea({ label, hint, error, optional, id, className, rows = 3, ...textarea }: TextAreaProps) {
  return (
    <Field label={label} hint={hint} error={error} optional={optional} id={id} className={className}>
      {(control) => <textarea rows={rows} className={controlClassName()} {...textarea} {...control} />}
    </Field>
  );
}
