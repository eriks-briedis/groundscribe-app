/**
 * The state every form here has: what was typed, what is wrong with it, and
 * whether it is being sent.
 *
 * Checks run when the form is submitted, not on every keystroke, and an error
 * leaves a field as soon as the field is edited. After a failed submit the
 * first field with an error takes focus, so the person continues where the
 * problem is. Typed values are never cleared by a failure.
 */
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type RefObject,
} from 'react';

import { ApiError } from '@/api/client';

export type FieldErrors<Name extends string> = Partial<Record<Name, string>>;

export interface FormOptions<Name extends string> {
  initial: Record<Name, string>;
  /** The checks the server would make, made before asking it. */
  validate: (values: Record<Name, string>) => FieldErrors<Name>;
  send: (values: Record<Name, string>) => Promise<void>;
  /**
   * The field a refusal belongs beside; `null` shows it above the button.
   * By default, the field a validation error names.
   */
  place?: (error: ApiError) => Name | null;
  /** The field to continue in when a refusal belongs to no field. */
  focusOnRefusal?: NoInfer<Name>;
}

export interface FieldBinding<Name extends string> {
  name: Name;
  value: string;
  error: string | undefined;
  onChange: (event: ChangeEvent<HTMLInputElement>) => void;
}

export interface Form<Name extends string> {
  ref: RefObject<HTMLFormElement | null>;
  values: Record<Name, string>;
  /** A refusal that belongs to no single field. */
  refusal: string | null;
  sending: boolean;
  field: (name: Name) => FieldBinding<Name>;
  /** For a control that is not a text input, such as a radio group. */
  setValue: (name: Name, value: string) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  reset: () => void;
}

function hasErrors<Name extends string>(errors: FieldErrors<Name>): boolean {
  return Object.values(errors).some(Boolean);
}

export function useForm<Name extends string>(options: FormOptions<Name>): Form<Name> {
  const { initial, validate, send, place, focusOnRefusal } = options;
  const ref = useRef<HTMLFormElement>(null);
  // The caller rebuilds `initial` every render; the first one is the form's blank state.
  const blank = useRef(initial);
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<FieldErrors<Name>>({});
  const [refusal, setRefusal] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  /** Counts failed submits; each one moves focus once. */
  const [failures, setFailures] = useState(0);

  useEffect(() => {
    if (failures === 0 || !ref.current) return;
    const invalid = ref.current.querySelector<HTMLElement>('[aria-invalid="true"]');
    const fallback = focusOnRefusal ? ref.current.elements.namedItem(focusOnRefusal) : null;
    const target = invalid ?? (fallback instanceof HTMLInputElement ? fallback : null);
    target?.focus();
    if (target instanceof HTMLInputElement && target !== invalid) target.select();
  }, [failures, focusOnRefusal]);

  const fail = (fieldErrors: FieldErrors<Name>, message: string | null) => {
    setErrors(fieldErrors);
    setRefusal(message);
    setFailures((count) => count + 1);
  };

  const refuse = (problem: unknown) => {
    if (!(problem instanceof ApiError)) {
      fail({}, String(problem));
      return;
    }
    const named = problem.field !== null && problem.field in values ? (problem.field as Name) : null;
    const name = place ? place(problem) : named;
    if (name === null) fail({}, problem.detail);
    else fail({ [name]: problem.detail } as FieldErrors<Name>, null);
  };

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (sending) return;
    const found = validate(values);
    if (hasErrors(found)) {
      fail(found, null);
      return;
    }
    setErrors({});
    setRefusal(null);
    setSending(true);
    send(values)
      .catch(refuse)
      .finally(() => setSending(false));
  };

  const setValue = (name: Name, value: string) => {
    setValues((current) => ({ ...current, [name]: value }));
    setErrors((current) => (current[name] ? { ...current, [name]: undefined } : current));
  };

  const field = (name: Name): FieldBinding<Name> => ({
    name,
    value: values[name],
    error: errors[name],
    onChange: (event) => setValue(name, event.target.value),
  });

  const reset = useCallback(() => {
    setValues(blank.current);
    setErrors({});
    setRefusal(null);
  }, []);

  return { ref, values, refusal, sending, field, setValue, onSubmit, reset };
}
