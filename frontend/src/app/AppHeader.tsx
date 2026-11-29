/**
 * The top bar.
 *
 * Three forms, by the room the window has. Wide, outside a project it carries the main navigation; inside
 * one it names the project, switches between its Sources and Editor, and leaves the right-hand side to
 * the screen (save status, undo, export). Narrower, the same row keeps the logo mark, the name and the
 * tabs, and what no longer fits moves into one "More" menu; on a phone the tabs go into it as well, so
 * that the header stays one row of 48 pixels. The logo leads back to Projects in all of them.
 *
 * Everything about the signed-in person arrives as props, so the header holds no session logic of its own.
 */
import type { ReactNode } from 'react';

import { Button } from '@/ui/Button';
import { LogoMark } from '@/ui/Icon';
import type { MenuItem } from '@/ui/Menu';
import { NavTabs, type NavTabItem } from '@/ui/Tabs';
import { useWindowWidth } from '@/ui/useWindowWidth';

import { HeaderMenu } from './HeaderMenu';
import { Link, buildPath } from './router';
import { ThemeToggle } from './theme';

import './AppHeader.css';

export interface HeaderUser {
  displayName: string;
  isAdmin: boolean;
}

export interface HeaderProject {
  id: string;
  /** A name, or a control that renames; the header only gives it its place. */
  title: ReactNode;
}

export interface AppHeaderProps {
  /** The signed-in person; omitted while nobody is signed in. */
  user?: HeaderUser;
  onSignOut?: () => void;
  /** Switches the header to its project form. */
  project?: HeaderProject;
  /** Project form only: replaces the default right-hand side. */
  actions?: ReactNode;
  /** Narrower than the wide form: what stays in the row beside the menu, such as where saving stands. */
  compact?: ReactNode;
  /** On a phone: what the screen adds to the menu, after the places of the project. */
  menuItems?: readonly MenuItem[];
  /** Moves to another page from the menu; a screen that must finish something first says how. */
  goTo?: (to: string) => void;
}

const MAIN_NAV: readonly NavTabItem[] = [
  { to: '/projects', label: 'Projects' },
  { to: '/settings/model', label: 'Settings', match: '/settings' },
];

const ADMIN_NAV: NavTabItem = { to: '/admin/accounts', label: 'Accounts', match: '/admin' };

const mainNav = (user?: HeaderUser): readonly NavTabItem[] => (user?.isAdmin ? [...MAIN_NAV, ADMIN_NAV] : MAIN_NAV);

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

function WideHeader({ user, onSignOut, project, actions }: AppHeaderProps) {
  if (project) {
    return (
      <header className="app-header app-header--project">
        <Brand />
        <span className="app-header__project-title">{project.title}</span>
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
      <NavTabs label="Main" items={mainNav(user)} />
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

function CompactHeader({ user, onSignOut, project, compact, menuItems, goTo, phone }: AppHeaderProps & { phone: boolean }) {
  return (
    <header className={phone ? 'app-header app-header--compact app-header--phone' : 'app-header app-header--compact'}>
      <Link to="/projects" className="app-header__brand" aria-label="GroundScribe, all projects">
        <LogoMark />
        {/* Outside a project there is no title to make room for. */}
        {project ? null : <span className="app-header__wordmark">GroundScribe</span>}
      </Link>
      {project ? <span className="app-header__project-title">{project.title}</span> : <span className="app-header__gap" />}
      {phone ? null : <NavTabs label={project ? 'Project' : 'Main'} items={project ? projectNav(project.id) : mainNav(user)} />}
      <div className="app-header__end">
        {compact}
        <HeaderMenu user={user} onSignOut={onSignOut} projectId={project?.id} showsProjectTabs={!phone} extra={menuItems} goTo={goTo} />
      </div>
    </header>
  );
}

export function AppHeader(props: AppHeaderProps) {
  const width = useWindowWidth();
  return width === 'wide' ? <WideHeader {...props} /> : <CompactHeader {...props} phone={width === 'phone'} />;
}
