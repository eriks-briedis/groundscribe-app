import { useState } from 'react';

import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../shared/ConfirmDialog';
import { RelativeTime } from '../shared/RelativeTime';

import type { Recovery } from './openForEditing';

interface RecoveredChangesProps {
  recovery: Exclude<Recovery, { kind: 'none' }>;
  /** Puts the text from this browser into the editor, to be saved on top of the article as it is now. */
  onOpenMine: () => void;
  /** Throws the text from this browser away. */
  onDiscard: () => void;
}

/** What to say, above the sheet, about text this browser kept from an earlier visit; only the person's choice removes it. */
export function RecoveredChanges({ recovery, onOpenMine, onDiscard }: RecoveredChangesProps) {
  const [confirming, setConfirming] = useState(false);
  const discard = (
    <Button variant="secondary" onClick={() => setConfirming(true)}>
      Discard them
    </Button>
  );

  return (
    <>
      {recovery.kind === 'brought-back' ? (
        <Banner tone="info" className="save-problem" actions={discard}>
          Changes that had not been saved were brought back from this browser.
        </Banner>
      ) : (
        <Banner
          tone="warning"
          className="save-problem"
          actions={
            <>
              <Button variant="secondary" onClick={onOpenMine}>
                Open my unsaved version
              </Button>
              {discard}
            </>
          }
        >
          This browser has changes from <RelativeTime at={recovery.storedAt} /> that were never saved, and the article
          has been changed since.
        </Banner>
      )}
      {confirming ? (
        <ConfirmDialog
          title="Discard the recovered changes?"
          consequence="The article goes back to the last saved version."
          confirmLabel="Discard"
          danger
          onConfirm={async () => onDiscard()}
          onClose={() => setConfirming(false)}
        />
      ) : null}
    </>
  );
}
