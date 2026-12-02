import type { ArticleRef } from '@/api/articles';

const KEY = 'groundscribe:last-article';

/** Where the start address kept the project, before a project held several articles. Its one article has the project's id. */
const PROJECT_KEY = 'groundscribe:last-project';

/** So that a later start can open the article the person was last in. */
export function rememberArticle({ projectId, articleId }: ArticleRef): void {
  try {
    localStorage.setItem(KEY, `${projectId}/${articleId}`);
    localStorage.removeItem(PROJECT_KEY);
  } catch {
    // Storage can be blocked or full; remembering is a convenience, not something to fail over.
  }
}

/** The article the person was last in, if one was remembered and storage can be read. */
export function lastArticle(): ArticleRef | null {
  try {
    const [projectId, articleId, ...rest] = (localStorage.getItem(KEY) ?? '').split('/');
    if (projectId && articleId && rest.length === 0) return { projectId, articleId };
    const project = localStorage.getItem(PROJECT_KEY);
    return project ? { projectId: project, articleId: project } : null;
  } catch {
    return null;
  }
}

function forgetWhen(gone: (remembered: ArticleRef) => boolean): void {
  try {
    const remembered = lastArticle();
    if (remembered === null || !gone(remembered)) return;
    localStorage.removeItem(KEY);
    localStorage.removeItem(PROJECT_KEY);
  } catch {
    // As above: a memory that cannot be changed is left as it is.
  }
}

/** Drops the memory of `article` when it is the one remembered, because it no longer exists. */
export function forgetArticle(article: ArticleRef): void {
  forgetWhen((remembered) => remembered.projectId === article.projectId && remembered.articleId === article.articleId);
}

/** Drops the memory of an article of the project when one is remembered, because the project no longer exists. */
export function forgetProject(projectId: string): void {
  forgetWhen((remembered) => remembered.projectId === projectId);
}
