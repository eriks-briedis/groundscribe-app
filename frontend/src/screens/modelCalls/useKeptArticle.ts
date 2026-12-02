import type { TraceScope } from '@/api/traces';
import { articleInSearch } from '@/app/modelCallPlaces';
import { useRoute } from '@/app/router';

/** The article a project's pages are kept to, from the address; `null` for the whole project and for the account's pages. */
export function useKeptArticle(scope: TraceScope): string | null {
  const { search } = useRoute();
  return scope.kind === 'project' ? articleInSearch(search) : null;
}
