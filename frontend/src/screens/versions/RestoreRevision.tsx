import { useState } from 'react';

import { openDocument, restoreRevision, type Revision } from '@/api/projects';
import { buildPath, navigate } from '@/app/router';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../shared/ConfirmDialog';

interface RestoreRevisionProps {
  projectId: string;
  revision: Revision;
  /** The article changed since the page was opened: nothing was restored. */
  onConflict: () => void;
}

/** Brings an earlier version back as the newest one, after asking. */
export function RestoreRevision({ projectId, revision, onConflict }: RestoreRevisionProps) {
  const [confirming, setConfirming] = useState(false);

  const restore = async () => {
    // The restore is based on the article as it is now, so only a change in between is refused.
    const current = await openDocument(projectId);
    const outcome = await restoreRevision(projectId, revision.ordinal, current.etag);
    if (outcome.status === 'conflict') {
      setConfirming(false);
      onConflict();
      return;
    }
    navigate(buildPath('/projects/:projectId/editor', { projectId }));
  };

  return (
    <>
      <Button variant="primary" size="lg" onClick={() => setConfirming(true)}>
        Restore revision {revision.ordinal}
      </Button>
      {confirming ? (
        <ConfirmDialog
          title={`Restore revision ${revision.ordinal}?`}
          consequence="The article becomes this version as a new revision. Nothing is deleted, and you can come back to the current one."
          confirmLabel="Restore"
          onConfirm={restore}
          onClose={() => setConfirming(false)}
        />
      ) : null}
    </>
  );
}
