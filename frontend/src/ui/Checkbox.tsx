import { useId, type InputHTMLAttributes, type ReactNode } from 'react';

import './choice.css';

export interface CheckboxProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'children'> {
  label: ReactNode;
  /** A second line under the label, announced as the description. */
  description?: ReactNode;
}

/** A native checkbox inside its label, so the whole row is the click target. */
export function Checkbox({ label, description, className, disabled, ...input }: CheckboxProps) {
  // With a description, the name must be the label alone, not the whole row.
  const labelId = useId();
  const descriptionId = useId();
  return (
    <label
      className={['choice', disabled ? 'choice--disabled' : '', className ?? ''].filter(Boolean).join(' ')}
    >
      <input
        type="checkbox"
        className="choice__input"
        disabled={disabled}
        aria-labelledby={description ? labelId : undefined}
        aria-describedby={description ? descriptionId : undefined}
        {...input}
      />
      <span className="choice__text">
        <span className="choice__label" id={labelId}>
          {label}
        </span>
        {description ? (
          <span className="choice__description" id={descriptionId}>
            {description}
          </span>
        ) : null}
      </span>
    </label>
  );
}
