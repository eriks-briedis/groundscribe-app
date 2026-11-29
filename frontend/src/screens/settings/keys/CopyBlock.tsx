import { useRef, useState } from 'react';

import { Button } from '@/ui/Button';

import { copyShortcut } from '../../shared/copyShortcut';
import { selectContents } from '../../shared/selectContents';

type CopyState = 'idle' | 'copied' | 'select';

export interface CopyBlockProps {
  label: string;
  text: string;
  buttonLabel: string;
  /** What is said once it is copied, such as "Key copied." */
  copiedText: string;
}

/** Text in a monospace box that wraps, with the button that copies it. */
export function CopyBlock({ label, text, buttonLabel, copiedText }: CopyBlockProps) {
  const [copy, setCopy] = useState<CopyState>('idle');
  const shown = useRef<HTMLPreElement>(null);

  const copyText = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopy('copied');
    } catch {
      // The clipboard is unavailable over plain HTTP; selecting the text leaves one keystroke.
      selectContents(shown.current);
      setCopy('select');
    }
  };

  return (
    <div className="copy-block">
      <span className="copy-block__label">{label}</span>
      <pre ref={shown} className="copy-block__text">
        {text}
      </pre>
      <div className="copy-block__copy">
        <Button variant="secondary" onClick={() => void copyText()}>
          {buttonLabel}
        </Button>
        <span role="status">
          {copy === 'copied' ? copiedText : null}
          {copy === 'select' ? `Could not copy. The text is selected: press ${copyShortcut()}.` : null}
        </span>
      </div>
    </div>
  );
}
