import { useEffect, useRef, type ReactNode } from 'react';

import { listArticles, type ArticleRef } from '@/api/articles';
import { getProject } from '@/api/projects';
import type { HeaderProject } from '@/app/AppHeader';
import { useResource } from '@/app/resource';
import { buildPath, navigate } from '@/app/router';
import type { MenuItem } from '@/ui/Menu';

import { distinctNames } from '../shared/articleNames';

import { useCreateArticle } from './useCreateArticle';

/** The screens of an article that the switcher keeps the writer on when it moves to another one. */
export type ArticleScreen = 'editor' | 'versions' | 'export' | 'draft';

const placeOf = (projectId: string, articleId: string, screen: ArticleScreen) =>
  buildPath(`/projects/:projectId/articles/:articleId/${screen}`, { projectId, articleId });

/**
 * What the header of an article's screen shows: the project's name, the article's title (`title`, which a
 * screen may make a control that renames it) and the menu that moves to another article of the project.
 *
 * Until the project and its articles are known the header has no name and the menu offers only a new
 * article; a failure to read them leaves it so, since the screen itself says when the article is gone.
 * `goTo` moves to another page; a screen that must finish something first says how. The menu calls the open
 * article `currentTitle` when that is given: the list was read when the screen opened, and a title the writer
 * changed since, or that the first heading gave the article, is known only to the screen. The project's name
 * follows its first article's title until it is renamed, so a change of that title reads the project again.
 */
export function useArticleHeader(
  article: ArticleRef,
  screen: ArticleScreen,
  title: ReactNode,
  goTo: (to: string) => void = navigate,
  currentTitle?: string,
): HeaderProject {
  const { projectId, articleId } = article;
  const project = useResource(() => getProject(projectId), [projectId]);
  const articles = useResource(() => listArticles(projectId), [projectId]);
  const creation = useCreateArticle(projectId, goTo);

  const titled = useRef(currentTitle);
  const { reload: readProjectAgain } = project;
  useEffect(() => {
    if (titled.current === currentTitle) return;
    titled.current = currentTitle;
    readProjectAgain();
  }, [currentTitle]);

  // The list was read when the screen opened, and again whenever the menu is opened. The open article has the title the screen knows.
  const listed = (articles.data ?? []).map((item) => (item.id === articleId && currentTitle !== undefined ? { ...item, title: currentTitle } : item));
  const names = distinctNames(listed);
  const items: MenuItem[] = [
    ...listed.map((item) => ({
      id: item.id,
      label: names.get(item.id) ?? item.title,
      group: 'articles',
      current: item.id === articleId,
      onSelect: () => goTo(placeOf(projectId, item.id, screen)),
    })),
    { id: 'new-article', label: 'New article', group: 'new', onSelect: () => void creation.create() },
  ];

  return { id: projectId, name: project.data?.title ?? '', article: { id: articleId, title, switch: items, problem: creation.problem, onSwitchOpen: articles.reload } };
}
