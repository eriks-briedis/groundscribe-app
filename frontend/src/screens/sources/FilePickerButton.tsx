import { useRef, type Ref } from 'react';

import { Button, type ButtonSize, type ButtonVariant } from '@/ui/Button';

interface FileInputProps {
  multiple?: boolean;
  onFiles: (files: File[]) => void;
  ref?: Ref<HTMLInputElement>;
}

/** The browser's file input, out of sight and out of the tab order: a button or a menu item opens it with `click()`. */
export function FileInput({ multiple = false, onFiles, ref }: FileInputProps) {
  return (
    <input
      ref={ref}
      type="file"
      multiple={multiple}
      className="visually-hidden"
      tabIndex={-1}
      aria-hidden="true"
      onChange={(event) => {
        const chosen = Array.from(event.target.files ?? []);
        // Cleared so that choosing the same file again is a change.
        event.target.value = '';
        if (chosen.length > 0) onFiles(chosen);
      }}
    />
  );
}

interface FilePickerButtonProps {
  label: string;
  /** Names the button for assistive technology when the visible label does not say enough. */
  accessibleName?: string;
  multiple?: boolean;
  variant?: ButtonVariant;
  size?: ButtonSize;
  onFiles: (files: File[]) => void;
}

/** A button that opens the browser's file picker. The input behind it is not a tab stop of its own. */
export function FilePickerButton({ label, accessibleName, multiple = false, variant, size, onFiles }: FilePickerButtonProps) {
  const input = useRef<HTMLInputElement>(null);

  return (
    <>
      <Button variant={variant} size={size} aria-label={accessibleName} onClick={() => input.current?.click()}>
        {label}
      </Button>
      <FileInput ref={input} multiple={multiple} onFiles={onFiles} />
    </>
  );
}
