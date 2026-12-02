import { listRevisions, openDocument, type ArticleRef } from '@/api/articles';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';
import { useArticleRef } from '../shared/useArticleRef';

import { OpenedVersions } from './OpenedVersions';

/** The article as it is now, and every version it has had. */
async function loadVersions(article: ArticleRef) {
  const [opened, revisions] = await Promise.all([openDocument(article), listRevisions(article)]);
  return { opened, revisions };
}

export function VersionsScreen({ projectId, articleId }: { projectId: string; articleId: string }) {
  const article = useArticleRef(projectId, articleId);
  const loaded = useResource(() => loadVersions(article), [article]);

  if (loaded.errorStatus === 404) return <NotFoundScreen />;
  // A reload shows the spinner too, so that everything on the page is drawn afresh from what came back.
  if (loaded.error === null && loaded.data !== null && !loaded.loading) {
    return <OpenedVersions opened={loaded.data.opened} revisions={loaded.data.revisions} onReload={loaded.reload} />;
  }

  return (
    <PendingPage
      opening="Opening the version history"
      failure="The version history could not be opened."
      error={loaded.error}
      onRetry={loaded.reload}
    />
  );
}
