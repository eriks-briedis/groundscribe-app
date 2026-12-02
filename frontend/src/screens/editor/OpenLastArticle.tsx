import { Redirect, buildPath } from '@/app/router';

import { lastArticle } from './lastArticle';

/** The start address: straight back into the article the person was last writing, or the list of projects. */
export function OpenLastArticle() {
  const article = lastArticle();
  const target = article === null ? '/projects' : buildPath('/projects/:projectId/articles/:articleId/editor', { ...article });
  return <Redirect to={target} />;
}
