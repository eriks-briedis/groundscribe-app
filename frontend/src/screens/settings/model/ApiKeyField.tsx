import type { ChangeEvent } from 'react';

import { Button } from '@/ui/Button';
import { PasswordField } from '@/ui/PasswordField';

export interface ApiKeyFieldProps {
  value: string;
  error: string | undefined;
  onChange: (event: ChangeEvent<HTMLInputElement>) => void;
  /** A key is stored on the server for this connection. */
  keySaved: boolean;
  removing: boolean;
  onRemove: () => void;
  onUndoRemove: () => void;
}

/** The key is never shown again: a saved one is replaced by typing, or removed with a button. */
export function ApiKeyField({
  value,
  error,
  onChange,
  keySaved,
  removing,
  onRemove,
  onUndoRemove,
}: ApiKeyFieldProps) {
  const keeping = keySaved && !removing;
  const typing = value !== '';
  return (
    <div className="key-field">
      <PasswordField
        label="API key"
        optional
        name="api_key"
        autoComplete="new-password"
        placeholder={keeping ? 'A key is saved. Type to replace it.' : 'Leave empty if the endpoint needs none'}
        hint="Kept encrypted on the server. Not shown again, not written to logs."
        value={value}
        error={error}
        onChange={onChange}
      />
      {keeping && !typing ? (
        <Button variant="quiet" size="sm" className="key-field__action" onClick={onRemove}>
          Remove the saved key
        </Button>
      ) : null}
      {removing && !typing ? (
        <p className="key-field__removal">
          The key will be removed when you save.{' '}
          <Button variant="quiet" size="sm" onClick={onUndoRemove}>
            Undo
          </Button>
        </p>
      ) : null}
    </div>
  );
}
