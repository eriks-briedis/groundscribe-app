import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';

import { ApiError } from '@/api/client';
import { Button } from '@/ui/Button';
import { controlClassName } from '@/ui/Field';

import './inline-rename.css';

interface InlineRenameProps {
  title: string;
  /** Names the field for assistive technology. */
  label: string;
  /** Shows Save and Cancel. Without them, leaving the field saves and Escape still cancels. */
  buttons?: boolean;
  /** Throws the server's refusal, which is said beside the field. */
  onSave: (title: string) => Promise<void>;
  /** Called after a save, a cancel, or a title left as it was. */
  onClose: () => void;
}

/** A title that turns into a text field: Enter saves, Escape cancels. */
export function InlineRename({ title, label, buttons = false, onSave, onClose }: InlineRenameProps) {
  const [value, setValue] = useState(title);
  const [problem, setProblem] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  // Escape removes the field, and a field that is leaving must not save on its way out.
  const cancelled = useRef(false);
  const problemId = useId();

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);

  const save = async () => {
    if (sending || cancelled.current) return;
    const next = value.trim();
    if (next === title) {
      onClose();
      return;
    }
    setSending(true);
    setProblem(null);
    try {
      await onSave(next);
      onClose();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
      setSending(false);
    }
  };

  const cancel = () => {
    cancelled.current = true;
    onClose();
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save();
  };

  const keyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    cancel();
  };

  return (
    <form className="inline-rename" onSubmit={submit}>
      <input
        ref={input}
        className={controlClassName('md')}
        aria-label={label}
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? problemId : undefined}
        value={value}
        onChange={(event) => {
          setValue(event.target.value);
          setProblem(null);
        }}
        onKeyDown={keyDown}
        onBlur={buttons ? undefined : () => void save()}
      />
      {buttons ? (
        <>
          <Button type="submit" variant="outline" aria-disabled={sending}>
            Save
          </Button>
          <Button variant="quiet" onClick={cancel}>
            Cancel
          </Button>
        </>
      ) : null}
      {problem ? (
        <span id={problemId} className="inline-rename__problem" role="alert">
          {problem}
        </span>
      ) : null}
    </form>
  );
}
