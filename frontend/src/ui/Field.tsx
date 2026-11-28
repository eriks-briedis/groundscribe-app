/**
 * A label, a control, and what is said about it.
 *
 * `Field` owns the wiring every form control needs and that is easy to get
 * half right: the label points at the control, the hint and the error are
 * announced with it through `aria-describedby`, and an error also sets
 * `aria-invalid`. The control is passed as a function so `Field` can hand it
 * those attributes, whatever element it is.
 */
import { useId, type ReactNode } from 'react';

import './Field.css';

/** The attributes a control must spread onto its element. */
export interface FieldControlProps {
  id: string;
  'aria-describedby'?: string;
  'aria-invalid'?: true;
}

/** What every field component accepts on top of its element's own attributes. */
export interface FieldLabelling {
  label: ReactNode;
  /** Shown under the control in muted text. */
  hint?: ReactNode;
  /** Shown under the control, announced as an error. Replaces nothing: the hint stays. */
  error?: ReactNode;
  /** Adds "(optional)" after the label. */
  optional?: boolean;
}

export interface FieldProps extends FieldLabelling {
  /** Use a specific id instead of a generated one. */
  id?: string;
  className?: string;
  children: (control: FieldControlProps) => ReactNode;
}

export function Field({ label, hint, error, optional, id, className, children }: FieldProps) {
  const generated = useId();
  const controlId = id ?? generated;
  const hintId = hint ? `${controlId}-hint` : undefined;
  const errorId = error ? `${controlId}-error` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(' ') || undefined;

  const control: FieldControlProps = { id: controlId };
  if (describedBy) control['aria-describedby'] = describedBy;
  if (error) control['aria-invalid'] = true;

  return (
    <div className={['field', error ? 'field--invalid' : '', className ?? ''].filter(Boolean).join(' ')}>
      <label className="field__label" htmlFor={controlId}>
        {label}
        {optional ? <span className="field__optional"> (optional)</span> : null}
      </label>
      {children(control)}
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
    </div>
  );
}

export type ControlSize = 'md' | 'lg';

export function controlClassName(size: ControlSize = 'md', mono = false, extra?: string): string {
  return ['control', `control--${size}`, mono ? 'control--mono' : '', extra ?? ''].filter(Boolean).join(' ');
}
