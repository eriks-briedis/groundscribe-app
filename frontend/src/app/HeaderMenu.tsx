/**
 * The header's "More" menu, for the forms of the header that have no room for its buttons.
 *
 * Its destinations are the ones the full header shows, in the same order, with the page the person is on
 * marked. On a phone, where the header has no room for the article menu, the project's articles follow the
 * places. What the screen adds (the editor's sources and panels) comes between them and the settings. Moving to another page goes through `goTo`, so that a screen can finish saving first.
 */
import { buildPath, isCurrentPath, navigate, useRoute } from '@/app/router';
import { articlePlace } from '@/app/modelCallPlaces';
import { Menu, type MenuItem } from '@/ui/Menu';

import type { HeaderProject } from './AppHeader';
import { useTheme, type Theme } from './theme';

export interface HeaderMenuProps {
  onSignOut?: () => void;
  /** The project the screen belongs to; without it the menu offers the main places. */
  project?: HeaderProject;
  /** The header shows the project's tabs and the article menu itself. */
  showsProjectTabs?: boolean;
  /** What the screen adds, after the places. */
  extra?: readonly MenuItem[];
  /** Moves to another page. Left out, the router does. */
  goTo?: (to: string) => void;
}

const THEMES: readonly { theme: Theme; label: string }[] = [
  { theme: 'system', label: 'System theme' },
  { theme: 'light', label: 'Light theme' },
  { theme: 'dark', label: 'Dark theme' },
];

function useMenuItems({ onSignOut, project, showsProjectTabs = false, extra = [], goTo = navigate }: HeaderMenuProps): MenuItem[] {
  const { pathname } = useRoute();
  const { theme, setTheme } = useTheme();

  const place = (id: string, label: string, to: string, match = to, exact = false): MenuItem => ({
    id,
    label,
    group: 'places',
    current: isCurrentPath(pathname, match, exact),
    onSelect: () => goTo(to),
  });
  const settings = { ...place('settings', 'Settings', '/settings/model', '/settings'), group: project === undefined ? 'places' : 'settings' };

  const projectPlaces = ({ id: projectId, article }: HeaderProject): MenuItem[] => {
    const inProject = (id: string, label: string, path: string) =>
      place(id, label, buildPath(`/projects/:projectId${path}`, { projectId }));
    const inArticle = (id: string, label: string, screen: string) =>
      place(id, label, buildPath(`/projects/:projectId/articles/:articleId/${screen}`, { projectId, articleId: article?.id ?? '' }));
    const articles = place('articles', 'Articles', buildPath('/projects/:projectId', { projectId }), undefined, true);
    return [
      ...(showsProjectTabs ? [] : [articles, inProject('sources', 'Sources', '/sources'), ...(article ? [inArticle('editor', 'Editor', 'editor')] : [])]),
      ...(article
        ? [
            inArticle('draft', 'Draft', 'draft'),
            inArticle('versions', 'Versions', 'versions'),
            inArticle('export', 'Export', 'export'),
            place('model-calls', 'Model calls', articlePlace({ projectId, articleId: article.id }), buildPath('/projects/:projectId/model-calls', { projectId })),
          ]
        : [inProject('model-calls', 'Model calls', '/model-calls')]),
    ];
  };

  const places: MenuItem[] = project === undefined ? [place('projects', 'Projects', '/projects'), settings] : projectPlaces(project);
  // Where the header has the article menu in its row, the items are not offered twice.
  const articles = showsProjectTabs ? [] : (project?.article?.switch ?? []);

  return [
    ...places,
    ...articles,
    ...extra.map((item) => ({ ...item, group: 'screen' })),
    ...(project === undefined ? [] : [settings]),
    ...THEMES.map(({ theme: choice, label }) => ({
      id: `theme-${choice}`,
      label,
      group: 'theme',
      checked: theme === choice,
      onSelect: () => setTheme(choice),
    })),
    ...(project === undefined && onSignOut ? [{ id: 'sign-out', label: 'Sign out', group: 'account', onSelect: onSignOut }] : []),
  ];
}

export function HeaderMenu(props: HeaderMenuProps) {
  // Where the header has the article menu in its row, that menu is the one that lists the articles.
  const onOpen = props.showsProjectTabs ? undefined : props.project?.article?.onSwitchOpen;
  return <Menu label="More" items={useMenuItems(props)} className="app-header__more" onOpen={onOpen} />;
}
