import { openDocument } from '@/api/articles';
import { getDraft } from '@/api/draft';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';
import { useArticleRef } from '../shared/useArticleRef';

import { OpenedDraft } from './OpenedDraft';

/** The brief for an article's draft; what the server knows of the article and of its drafts comes first. */
export function DraftScreen({ projectId, articleId }: { projectId: string; articleId: string }) {
  const ref = useArticleRef(projectId, articleId);
  // Opening the article is how its title is learned, and how an unknown article is told from a known one.
  const opened = useResource(async () => {
    const [document, state] = await Promise.all([openDocument(ref), getDraft(ref)]);
    return { article: document.article, state };
  }, [ref]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedDraft article={opened.data.article} state={opened.data.state} />;

  return (
    <PendingPage
      opening="Opening the draft brief"
      failure="The draft brief could not be opened."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
