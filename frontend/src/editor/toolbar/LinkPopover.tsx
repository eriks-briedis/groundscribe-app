import { useState, type FormEvent, type KeyboardEvent } from 'react';

import { Button } from '@/ui/Button';
import { TextField } from '@/ui/TextField';

import { isAllowedHref } from '../schema/link';

export interface LinkPopoverProps {
  /** The address of the link being edited, or `null` for a new one. */
  current: string | null;
  /** Returns false when the address cannot be used. */
  onApply: (address: string) => boolean;
  onRemove: () => void;
  onCancel: () => void;
}

/** The small form under the Link button: enter, change or remove an address. */
export function LinkPopover({ current, onApply, onRemove, onCancel }: LinkPopoverProps) {
  const [address, setAddress] = useState(current ?? '');
  const [invalid, setInvalid] = useState(false);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setInvalid(!onApply(address));
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    onCancel();
  };

  return (
    <form className="editor-link" role="dialog" aria-label="Link" onSubmit={submit} onKeyDown={onKeyDown} noValidate>
      <TextField
        label="Link address"
        mono
        autoFocus
        inputMode="url"
        placeholder="https://"
        value={address}
        error={invalid ? 'Enter a web address (http or https) or an email address.' : undefined}
        onChange={(event) => {
          setAddress(event.target.value);
          setInvalid(false);
        }}
      />
      <div className="editor-link__actions">
        <Button type="submit" variant="primary" size="sm">
          Apply
        </Button>
        {current !== null ? (
          <Button variant="quiet" size="sm" onClick={onRemove}>
            Remove link
          </Button>
        ) : null}
        <Button variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        {current !== null && isAllowedHref(current) ? (
          <Button href={current} target="_blank" rel="noopener noreferrer" variant="quiet" size="sm">
            Open link
          </Button>
        ) : null}
      </div>
    </form>
  );
}
