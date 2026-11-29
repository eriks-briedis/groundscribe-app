import { useRef } from 'react';

import { Button, type ButtonSize, type ButtonVariant } from '@/ui/Button';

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
export function FilePickerButton({
  label,
  accessibleName,
  multiple = false,
  variant,
  size,
  onFiles,
}: FilePickerButtonProps) {
  const input = useRef<HTMLInputElement>(null);

  return (
    <>
      <Button variant={variant} size={size} aria-label={accessibleName} onClick={() => input.current?.click()}>
        {label}
      </Button>
      <input
        ref={input}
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
    </>
  );
}
