import { useState } from 'react';

import { buildPath } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { hasBackup } from '../editor/localBackup';

/**
 * For the screens that show the article as the server has it: this browser
 * holds text that is not there, and the editor is where it is dealt with.
 */
export function UnsavedChangesNotice({ projectId }: { projectId: string }) {
  // Looked at once, when the screen loads; the editor is the only place that changes it.
  const [kept] = useState(() => hasBackup(projectId));
  if (!kept) return null;

  return (
    <Banner
      tone="warning"
      actions={
        <Button variant="secondary" href={buildPath('/projects/:projectId/editor', { projectId })}>
          Open the editor
        </Button>
      }
    >
      This browser has changes to this article that are not saved yet, so they are not shown here.
    </Banner>
  );
}
