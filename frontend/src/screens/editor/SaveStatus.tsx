import { Button } from '@/ui/Button';

import type { SaveStatus as Status } from './documentSaver';
import type { DocumentSaving } from './useDocumentSaving';

const TEXT: Record<Exclude<Status, 'saved'>, string> = {
  unsaved: 'Unsaved changes',
  saving: 'Saving…',
  offline: 'Not saved. Retrying…',
  conflict: 'Not saved: changed elsewhere',
  invalid: 'Not saved',
  'signed-out': 'Not saved: you were signed out',
};

function saveStatusText(status: Status, revision: number): string {
  return status === 'saved' ? `Saved, revision ${revision}` : TEXT[status];
}

export function SaveStatus({ saving }: { saving: DocumentSaving }) {
  // While the text is being saved or is saved, the browser's copy no longer matters.
  const unprotected = saving.backupFailed && saving.status !== 'saved' && saving.status !== 'saving';
  return (
    <>
      <span className="save-state">
        <span className="save-status" aria-live="polite">
          {saveStatusText(saving.status, saving.revision)}
        </span>
        {unprotected ? (
          <span className="save-warning" role="alert">
            This browser cannot keep a safety copy. Do not close the tab until it says Saved.
          </span>
        ) : null}
      </span>
      {saving.status === 'offline' ? (
        <Button variant="quiet" size="sm" onClick={saving.retryNow}>
          Retry now
        </Button>
      ) : null}
    </>
  );
}
