import { useState } from 'react';

import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../shared/ConfirmDialog';

import type { DocumentSaving } from './useDocumentSaving';

interface SaveProblemsProps {
  saving: DocumentSaving;
  /** Puts the newer copy in the editor and tells `saving` about it. */
  onLoadNewer: () => Promise<void>;
}

/** What to say, above the sheet, when saving has stopped and needs the person. */
export function SaveProblems({ saving, onLoadNewer }: SaveProblemsProps) {
  const [confirming, setConfirming] = useState(false);

  if (saving.status === 'invalid') {
    return (
      <Banner tone="error" className="save-problem">
        {saving.problem} Your text is still here. Copy it before reloading.
      </Banner>
    );
  }
  if (saving.status !== 'conflict') return null;

  return (
    <>
      <Banner
        tone="warning"
        title="This article was changed somewhere else."
        className="save-problem"
        actions={
          <>
            <Button variant="secondary" onClick={() => setConfirming(true)}>
              Load the newer version
            </Button>
            <Button variant="secondary" onClick={saving.keepMine}>
              Keep mine
            </Button>
          </>
        }
      >
        Another tab or device saved a newer version (revision {saving.conflictRevision}). Nothing was
        overwritten.
      </Banner>
      {confirming ? (
        <ConfirmDialog
          title="Discard your changes in this tab?"
          consequence="The newer version replaces what is in the editor. The text you typed since the last save is lost."
          confirmLabel="Discard and load"
          danger
          onConfirm={async () => {
            await onLoadNewer();
            setConfirming(false);
          }}
          onClose={() => setConfirming(false)}
        />
      ) : null}
    </>
  );
}
