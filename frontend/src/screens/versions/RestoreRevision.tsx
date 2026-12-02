import { useState } from 'react';

import { restoreRevision, type ArticleRef, type Revision } from '@/api/articles';
import { buildPath, navigateFromHere } from '@/app/router';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../shared/ConfirmDialog';

interface RestoreRevisionProps {
  article: ArticleRef;
  revision: Revision;
  /** The etag of the article when this page was loaded, which is what the server compares. */
  etag: string;
  /** The article changed since the page was opened: nothing was restored. */
  onConflict: () => void;
}

/** Brings an earlier version back as the newest one, after asking. */
export function RestoreRevision({ article, revision, etag, onConflict }: RestoreRevisionProps) {
  const [confirming, setConfirming] = useState(false);

  const restore = async () => {
    const navigateLater = navigateFromHere();
    // Based on the article as this page showed it, so a change made since is refused rather than replaced unseen.
    const outcome = await restoreRevision(article, revision.ordinal, etag);
    if (outcome.status === 'conflict') {
      setConfirming(false);
      onConflict();
      return;
    }
    navigateLater(buildPath('/projects/:projectId/articles/:articleId/editor', { ...article }));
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
