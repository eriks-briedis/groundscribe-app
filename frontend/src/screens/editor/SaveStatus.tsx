import { Button } from '@/ui/Button';

import type { SaveStatus as Status } from './documentSaver';
import type { DocumentSaving } from './useDocumentSaving';

const TEXT: Record<Exclude<Status, 'saved'>, string> = {
  unsaved: 'Unsaved changes',
  saving: 'Saving…',
  offline: 'Not saved. Retrying…',
  conflict: 'Not saved: changed elsewhere',
  invalid: 'Not saved',
};

function saveStatusText(status: Status, revision: number): string {
  return status === 'saved' ? `Saved, revision ${revision}` : TEXT[status];
}

export function SaveStatus({ saving }: { saving: DocumentSaving }) {
  return (
    <>
      <span className="save-status" aria-live="polite">
        {saveStatusText(saving.status, saving.revision)}
      </span>
      {saving.status === 'offline' ? (
        <Button variant="quiet" size="sm" onClick={saving.retryNow}>
          Retry now
        </Button>
      ) : null}
    </>
  );
}
