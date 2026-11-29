/**
 * The header's "More" menu, for the forms of the header that have no room for its buttons.
 *
 * Its destinations are the ones the full header shows, in the same order, with the page the person is on
 * marked. What the screen adds (the editor's sources and panels) comes between the places and the
 * settings. Moving to another page goes through `goTo`, so that a screen can finish saving first.
 */
import { buildPath, isCurrentPath, navigate, useRoute } from '@/app/router';
import { Menu, type MenuItem } from '@/ui/Menu';

import { useTheme, type Theme } from './theme';

export interface MenuUser {
  isAdmin: boolean;
}

export interface HeaderMenuProps {
  user?: MenuUser;
  onSignOut?: () => void;
  /** The project the screen belongs to; without it the menu offers the main places. */
  projectId?: string;
  /** The header shows the project's Sources and Editor itself. */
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

function useMenuItems({ user, onSignOut, projectId, showsProjectTabs = false, extra = [], goTo = navigate }: HeaderMenuProps): MenuItem[] {
  const { pathname } = useRoute();
  const { theme, setTheme } = useTheme();

  const place = (id: string, label: string, to: string, match = to): MenuItem => ({
    id,
    label,
    group: 'places',
    current: isCurrentPath(pathname, match),
    onSelect: () => goTo(to),
  });
  const projectPlace = (id: string, label: string, path: string) =>
    place(id, label, buildPath(`/projects/:projectId/${path}`, { projectId: projectId ?? '' }));

  const settings = { ...place('settings', 'Settings', '/settings/model', '/settings'), group: projectId === undefined ? 'places' : 'settings' };
  const places: MenuItem[] =
    projectId === undefined
      ? [
          place('projects', 'Projects', '/projects'),
          settings,
          ...(user?.isAdmin ? [place('accounts', 'Accounts', '/admin/accounts', '/admin')] : []),
        ]
      : [
          ...(showsProjectTabs ? [] : [projectPlace('sources', 'Sources', 'sources'), projectPlace('editor', 'Editor', 'editor')]),
          projectPlace('draft', 'Draft', 'draft'),
          projectPlace('versions', 'Versions', 'versions'),
          projectPlace('export', 'Export', 'export'),
        ];

  return [
    ...places,
    ...extra.map((item) => ({ ...item, group: 'screen' })),
    ...(projectId === undefined ? [] : [settings]),
    ...THEMES.map(({ theme: choice, label }) => ({
      id: `theme-${choice}`,
      label,
      group: 'theme',
      checked: theme === choice,
      onSelect: () => setTheme(choice),
    })),
    ...(projectId === undefined && onSignOut ? [{ id: 'sign-out', label: 'Sign out', group: 'account', onSelect: onSignOut }] : []),
  ];
}

export function HeaderMenu(props: HeaderMenuProps) {
  return <Menu label="More" items={useMenuItems(props)} className="app-header__more" />;
}
