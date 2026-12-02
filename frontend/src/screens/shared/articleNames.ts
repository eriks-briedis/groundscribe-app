import { absoluteTime } from './relativeTime';

interface Named {
  id: string;
  title: string;
  updated_at: string;
}

/**
 * What each article is called where only names are shown, such as a menu or a list to choose from, by id.
 * A title that another article has too is followed by when that article was last changed, so that
 * the writer can tell them apart.
 */
export function distinctNames(articles: readonly Named[]): ReadonlyMap<string, string> {
  const count = new Map<string, number>();
  for (const { title } of articles) count.set(title, (count.get(title) ?? 0) + 1);
  return new Map(articles.map(({ id, title, updated_at: changed }) => [id, (count.get(title) ?? 0) > 1 ? `${title} · changed ${absoluteTime(changed)}` : title]));
}
