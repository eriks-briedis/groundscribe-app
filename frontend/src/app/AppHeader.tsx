/**
 * The top bar.
 *
 * Two forms. Outside a project it carries the main navigation; inside one it
 * names the project, switches between its Sources and Editor, and leaves the
 * right-hand side to the screen (save status, undo, export).
 *
 * Everything about the signed-in person arrives as props, so the header holds
 * no session logic of its own.
 */
import type { ReactNode } from 'react';

import { Button } from '@/ui/Button';
import { LogoMark } from '@/ui/Icon';
import { NavTabs, type NavTabItem } from '@/ui/Tabs';

import { Link, buildPath } from './router';
import { ThemeToggle } from './theme';

import './AppHeader.css';

export interface HeaderUser {
  displayName: string;
  isAdmin: boolean;
}

export interface HeaderProject {
  id: string;
  title: string;
}

export interface AppHeaderProps {
  /** The signed-in person; omitted while nobody is signed in. */
  user?: HeaderUser;
  onSignOut?: () => void;
  /** Switches the header to its project form. */
  project?: HeaderProject;
  /** Project form only: replaces the default right-hand side. */
  actions?: ReactNode;
}

const MAIN_NAV: readonly NavTabItem[] = [
  { to: '/projects', label: 'Projects' },
  { to: '/settings/model', label: 'Settings', match: '/settings' },
];

const ADMIN_NAV: NavTabItem = { to: '/admin/accounts', label: 'Accounts', match: '/admin' };

function projectNav(projectId: string): NavTabItem[] {
  return [
    { to: buildPath('/projects/:projectId/sources', { projectId }), label: 'Sources' },
    { to: buildPath('/projects/:projectId/editor', { projectId }), label: 'Editor' },
  ];
}

function Brand() {
  return (
    <Link to="/projects" className="app-header__brand">
      <LogoMark />
      <span className="app-header__wordmark">GroundScribe</span>
    </Link>
  );
}

export function AppHeader({ user, onSignOut, project, actions }: AppHeaderProps) {
  if (project) {
    return (
      <header className="app-header app-header--project">
        <Brand />
        <div className="app-header__crumbs">
          <Link to="/projects">Projects</Link>
          <span aria-hidden="true">/</span>
          <span className="app-header__project-title">{project.title}</span>
        </div>
        <NavTabs label="Project" items={projectNav(project.id)} />
        <div className="app-header__end">
          {actions ?? (
            <>
              <Link to="/settings/model" className="app-header__quiet-link">
                Settings
              </Link>
              {user ? <span className="app-header__user">{user.displayName}</span> : null}
            </>
          )}
          <ThemeToggle />
        </div>
      </header>
    );
  }

  return (
    <header className="app-header">
      <Brand />
      <NavTabs label="Main" items={user?.isAdmin ? [...MAIN_NAV, ADMIN_NAV] : MAIN_NAV} />
      <div className="app-header__end">
        {user ? (
          <span className="app-header__user">
            {user.isAdmin ? `${user.displayName} · Administrator` : user.displayName}
          </span>
        ) : null}
        {user && onSignOut ? (
          <Button className="app-header__sign-out" onClick={onSignOut}>
            Sign out
          </Button>
        ) : null}
        <ThemeToggle />
      </div>
    </header>
  );
}
