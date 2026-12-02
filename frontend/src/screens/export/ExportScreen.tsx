import { openDocument } from '@/api/articles';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';
import { useArticleRef } from '../shared/useArticleRef';

import { OpenedExport } from './OpenedExport';

export function ExportScreen({ projectId, articleId }: { projectId: string; articleId: string }) {
  const article = useArticleRef(projectId, articleId);
  const opened = useResource(() => openDocument(article), [article]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedExport opened={opened.data} />;

  return (
    <PendingPage
      opening="Opening the article"
      failure="This article could not be opened for export."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
