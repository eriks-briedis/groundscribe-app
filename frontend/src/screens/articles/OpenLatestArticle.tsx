import { listArticles } from '@/api/articles';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';
import { Redirect, buildPath, useRoute } from '@/app/router';

import { PendingPage } from '../shared/PendingPage';

import type { ArticleScreen } from './useArticleHeader';

interface OpenLatestArticleProps {
  projectId: string;
  /** The screen the address named, from before a project held several articles. */
  screen: ArticleScreen;
}

/** An address from before a project held several articles: it leads to the same screen of the article saved last, or to the project's page when there is none. */
export function OpenLatestArticle({ projectId, screen }: OpenLatestArticleProps) {
  const { search } = useRoute();
  const articles = useResource(() => listArticles(projectId), [projectId]);

  if (articles.errorStatus === 404) return <NotFoundScreen />;
  if (articles.data === null) {
    return <PendingPage opening="Opening the article" failure="This project could not be opened." error={articles.error} onRetry={articles.reload} />;
  }
  const [latest] = articles.data;
  const target =
    latest === undefined
      ? buildPath('/projects/:projectId', { projectId })
      : `${buildPath(`/projects/:projectId/articles/:articleId/${screen}`, { projectId, articleId: latest.id })}${search}`;
  return <Redirect to={target} />;
}
