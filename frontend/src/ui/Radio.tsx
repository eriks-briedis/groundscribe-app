import { useId, type InputHTMLAttributes, type ReactNode } from 'react';

import './choice.css';
import './Field.css';

export interface RadioProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'children'> {
  label: ReactNode;
  description?: ReactNode;
  /** A bordered row, as in the "attach evidence" passage list. */
  card?: boolean;
}

/** One native radio inside its label. Group several with `RadioGroup`. */
export function Radio({ label, description, card = false, className, disabled, ...input }: RadioProps) {
  // With a description, the name must be the label alone, not the whole row.
  const labelId = useId();
  const descriptionId = useId();
  const classes = ['choice', card ? 'choice--card' : '', disabled ? 'choice--disabled' : '', className ?? '']
    .filter(Boolean)
    .join(' ');
  return (
    <label className={classes}>
      <input
        type="radio"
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

export interface RadioOption<Value extends string = string> {
  value: Value;
  label: ReactNode;
  description?: ReactNode;
  disabled?: boolean;
}

export interface RadioGroupProps<Value extends string = string> {
  /** The question, rendered as the fieldset's legend. */
  legend: ReactNode;
  options: readonly RadioOption<Value>[];
  value: Value | null;
  onChange: (value: Value) => void;
  /** Shared `name`; generated when omitted. */
  name?: string;
  /** `card` gives each option a bordered row. */
  variant?: 'plain' | 'card';
  hint?: ReactNode;
  error?: ReactNode;
  disabled?: boolean;
  className?: string;
}

/**
 * A set of radios under one question.
 *
 * A `fieldset` with a `legend`, so the question is announced with each option,
 * and native radios, so arrow keys move the choice without any code here.
 */
export function RadioGroup<Value extends string = string>({
  legend,
  options,
  value,
  onChange,
  name,
  variant = 'plain',
  hint,
  error,
  disabled,
  className,
}: RadioGroupProps<Value>) {
  const generated = useId();
  const groupName = name ?? generated;
  const hintId = hint ? `${generated}-hint` : undefined;
  const errorId = error ? `${generated}-error` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(' ') || undefined;

  return (
    <fieldset
      className={['radio-group', `radio-group--${variant}`, className ?? ''].filter(Boolean).join(' ')}
      aria-describedby={describedBy}
      aria-invalid={error ? true : undefined}
      disabled={disabled}
    >
      <legend className="radio-group__legend">{legend}</legend>
      <div className="radio-group__options">
        {options.map((option) => (
          <Radio
            key={option.value}
            name={groupName}
            value={option.value}
            label={option.label}
            description={option.description}
            disabled={option.disabled}
            card={variant === 'card'}
            checked={value === option.value}
            onChange={() => onChange(option.value)}
          />
        ))}
      </div>
      {error ? (
        <span className="field__error" id={errorId} role="alert">
          {error}
        </span>
      ) : null}
      {hint ? (
        <span className="field__hint" id={hintId}>
          {hint}
        </span>
      ) : null}
    </fieldset>
  );
}
