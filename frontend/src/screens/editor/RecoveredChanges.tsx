import { useState } from 'react';

import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../shared/ConfirmDialog';
import { RelativeTime } from '../shared/RelativeTime';

import { OlderVersions } from './OlderVersions';
import type { Backup } from './localBackup';
import type { Candidate } from './openForEditing';

interface RecoveredChangesProps {
  candidate: Candidate;
  /** The other copies this browser kept, newest first. */
  older: Backup[];
  /** Puts a copy in the editor, to be saved on top of the article as it is now. */
  onOpen: (copy: Backup) => void;
  /** Throws the candidate away. Rejects when that could not be done. */
  onDiscard: () => Promise<void>;
  /** Keeps the recovered text in the editor and takes the notice about it away. */
  onKeep: () => void;
  onDeleteCopy: (copy: Backup) => void;
}

function versions(count: number): string {
  return count === 1 ? '1 older unsaved version' : `${count} older unsaved versions`;
}

/** What to say, above the sheet, about text this browser kept from an earlier visit; only the person's choice removes it. */
export function RecoveredChanges({ candidate, older, onOpen, onDiscard, onKeep, onDeleteCopy }: RecoveredChangesProps) {
  const [confirming, setConfirming] = useState(false);
  const [listing, setListing] = useState(false);

  if (candidate.kind === 'none' && older.length === 0) return null;

  const show =
    older.length > 0 ? (
      <Button variant="secondary" onClick={() => setListing(true)}>
        Show them
      </Button>
    ) : null;
  const discard = (
    <Button variant="secondary" onClick={() => setConfirming(true)}>
      Discard them
    </Button>
  );
  // Its own element, so that the sentence the banner is about stays a sentence of its own.
  const aboutOlder =
    older.length > 0 ? <span> There {older.length === 1 ? 'is' : 'are'} {versions(older.length)} in this browser as well.</span> : null;

  return (
    <>
      {candidate.kind === 'brought-back' ? (
        <Banner
          tone="info"
          className="save-problem"
          onDismiss={onKeep}
          actions={
            <>
              {show}
              {discard}
            </>
          }
        >
          Changes that had not been saved were brought back from this browser.
          {aboutOlder}
        </Banner>
      ) : candidate.kind === 'changed-since' ? (
        <Banner
          tone="warning"
          className="save-problem"
          actions={
            <>
              <Button variant="secondary" onClick={() => onOpen(candidate.backup)}>
                Open my unsaved version
              </Button>
              {show}
              {discard}
            </>
          }
        >
          This browser has changes from <RelativeTime at={candidate.backup.storedAt} /> that were never saved, and the
          article has been changed since.
          {aboutOlder}
        </Banner>
      ) : (
        <Banner tone="warning" className="save-problem" actions={show}>
          There {older.length === 1 ? 'is 1 unsaved version' : `are ${older.length} unsaved versions`} of this article in
          this browser.
        </Banner>
      )}
      {confirming ? (
        <ConfirmDialog
          title="Discard the recovered changes?"
          consequence={`The article goes back to the last saved version.${older.length > 0 ? ' The older unsaved versions stay in this browser.' : ''}`}
          confirmLabel="Discard"
          danger
          onConfirm={async () => {
            await onDiscard();
            setConfirming(false);
          }}
          onClose={() => setConfirming(false)}
        />
      ) : null}
      {listing && older.length > 0 ? (
        <OlderVersions
          copies={older}
          onOpen={(copy) => {
            setListing(false);
            onOpen(copy);
          }}
          onDelete={(copy) => {
            if (older.length === 1) setListing(false);
            onDeleteCopy(copy);
          }}
          onClose={() => setListing(false)}
        />
      ) : null}
    </>
  );
}
