import { useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { buildPath } from '@/app/router';
import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { hasBackup } from '../editor/localBackup';

/**
 * For the screens that show the article as the server has it: this browser
 * holds text of the signed-in person's that is not there, and the editor is
 * where it is dealt with.
 */
export function UnsavedChangesNotice({ article }: { article: ArticleRef }) {
  // Looked at once, when the screen loads; the editor is the only place that changes it.
  const { user } = useSession();
  const [kept] = useState(() => user !== null && hasBackup(user.id, article.articleId));
  if (!kept) return null;

  return (
    <Banner
      tone="warning"
      actions={
        <Button variant="secondary" href={buildPath('/projects/:projectId/articles/:articleId/editor', { ...article })}>
          Open the editor
        </Button>
      }
    >
      This browser has changes to this article that are not saved yet, so they are not shown here.
    </Banner>
  );
}
