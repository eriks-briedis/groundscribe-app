import { useEffect, useState, type RefObject } from 'react';

import { Button } from '@/ui/Button';

import { copyShortcut } from '../shared/copyShortcut';
import { selectContents } from '../shared/selectContents';

import { downloadMarkdown } from './downloadMarkdown';

type CopyState = 'idle' | 'copied' | 'select';

/** How long "Copied" stays up. */
const COPIED_MS = 4000;

interface ExportActionsProps {
  fileName: string;
  markdown: string;
  /** The text on show, which is selected when the clipboard cannot be written to. */
  preview: RefObject<HTMLElement | null>;
}

/** Download the file, or put its text on the clipboard. */
export function ExportActions({ fileName, markdown, preview }: ExportActionsProps) {
  const [copy, setCopy] = useState<CopyState>('idle');

  // A message about text that has since changed would be about something else.
  useEffect(() => setCopy('idle'), [markdown]);

  useEffect(() => {
    if (copy !== 'copied') return undefined;
    const timer = setTimeout(() => setCopy('idle'), COPIED_MS);
    return () => clearTimeout(timer);
  }, [copy]);

  const copyMarkdown = async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      setCopy('copied');
    } catch {
      // The clipboard is unavailable over plain HTTP; selecting the text leaves one keystroke.
      selectContents(preview.current);
      setCopy('select');
    }
  };

  return (
    <div className="export-actions">
      <Button variant="primary" size="xl" onClick={() => downloadMarkdown(fileName, markdown)}>
        Download .md
      </Button>
      <Button variant="outline" size="xl" onClick={() => void copyMarkdown()}>
        Copy Markdown
      </Button>
      <span role="status" className="export-actions__result">
        {copy === 'copied' ? 'Copied' : null}
        {copy === 'select' ? `Press ${copyShortcut()} to copy` : null}
      </span>
    </div>
  );
}
