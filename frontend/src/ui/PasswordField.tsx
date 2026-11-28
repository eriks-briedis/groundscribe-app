import { useState, type InputHTMLAttributes } from 'react';

import { Field, controlClassName, type ControlSize, type FieldLabelling } from './Field';
import { Icon } from './Icon';

export interface PasswordFieldProps
  extends FieldLabelling,
    Omit<InputHTMLAttributes<HTMLInputElement>, 'size' | 'type' | 'children'> {
  size?: ControlSize;
}

/**
 * A password input that can show what was typed.
 *
 * Long passphrases are what the product asks for, and they are hard to type
 * blind. The toggle is a button with a pressed state, so it is reachable and
 * its state is announced.
 */
export function PasswordField({
  label,
  hint,
  error,
  optional,
  size,
  id,
  className,
  autoComplete = 'current-password',
  ...input
}: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);

  return (
    <Field label={label} hint={hint} error={error} optional={optional} id={id} className={className}>
      {(control) => (
        <div className="password">
          <input
            type={visible ? 'text' : 'password'}
            className={controlClassName(size)}
            autoComplete={autoComplete}
            {...input}
            {...control}
          />
          <button
            type="button"
            className="password__toggle"
            aria-label="Show password"
            aria-pressed={visible}
            title={visible ? 'Hide password' : 'Show password'}
            onClick={() => setVisible((value) => !value)}
          >
            <Icon name={visible ? 'eye-off' : 'eye'} size={18} />
          </button>
        </div>
      )}
    </Field>
  );
}
