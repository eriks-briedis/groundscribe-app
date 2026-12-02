import { listArticles, type ArticleSummary } from '@/api/articles';
import { useResource, type Resource } from '@/app/resource';

/** The articles of a project, read once for the page: their titles name the rows of its model calls and fill its article filter. */
export function useProjectArticles(projectId: string): Resource<readonly ArticleSummary[]> {
  return useResource(() => listArticles(projectId), [projectId]);
}
