/**
 * What is shown when the editor cannot open a document.
 *
 * `documentFromJSON` refuses a document that does not fit the schema rather
 * than load part of it. Wrapped in this boundary, that refusal is a message
 * in place of the editor, with the stored JSON at hand so nothing is lost,
 * instead of an error that takes the whole application down.
 */
import { useRef, useState, type ReactNode } from 'react';

import { Button } from '@/ui/Button';
import { ErrorBoundary } from '@/ui/ErrorBoundary';
import { TextArea } from '@/ui/TextArea';

import type { DocumentJSON } from './types';

type CopyState = 'idle' | 'copied' | 'select';

function DocumentProblem({ error, source }: { error: Error; source: DocumentJSON | undefined }) {
  const json = source === undefined ? null : JSON.stringify(source, null, 2);
  const [copy, setCopy] = useState<CopyState>('idle');
  const shown = useRef<HTMLDivElement>(null);

  const copyJson = async () => {
    if (json === null) return;
    try {
      await navigator.clipboard.writeText(json);
      setCopy('copied');
    } catch {
      // The clipboard is unavailable over plain HTTP; selecting the text leaves one keystroke.
      shown.current?.querySelector('textarea')?.select();
      setCopy('select');
    }
  };

  return (
    <div className="editor-problem" role="alert">
      <h2 className="editor-problem__title">This document could not be opened</h2>
      <p>
        It does not have the form the editor reads, so it is not shown rather than shown in part.
        Nothing was changed or deleted.
      </p>
      <p className="mono editor-problem__reason">{error.message}</p>
      {json === null ? null : (
        <div ref={shown} className="editor-problem__source">
          <TextArea label="The document as stored (JSON)" className="mono" readOnly rows={8} value={json} />
          <div className="editor-problem__actions">
            <Button variant="secondary" onClick={() => void copyJson()}>
              Copy JSON
            </Button>
            <span role="status">
              {copy === 'copied' ? 'Copied.' : null}
              {copy === 'select' ? 'Could not copy. The JSON is selected: press Ctrl+C.' : null}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

export interface EditorErrorBoundaryProps {
  /** The document the editor inside was given, offered for copying if it cannot be opened. */
  document?: DocumentJSON;
  /** The `<Editor>`. Give the boundary a new `key` to try again with another document. */
  children: ReactNode;
}

export function EditorErrorBoundary({ document: source, children }: EditorErrorBoundaryProps) {
  return <ErrorBoundary fallback={(error) => <DocumentProblem error={error} source={source} />}>{children}</ErrorBoundary>;
}
