/**
 * The top bar.
 *
 * Three forms, by the room the window has. Wide, outside a project it carries the main navigation; inside
 * one it names the project (a link to its page), switches between its Articles, Sources and Editor, and
 * leaves the right-hand side to the screen (save status, undo, export). On the screens of one article the
 * article's title follows the project's name, with a menu that moves to another article. Narrower, the
 * same row keeps the logo mark, the names and the tabs, and what no longer fits moves into one "More"
 * menu; on a phone the tabs and the article menu go into it as well, so that the header stays one row of
 * 48 pixels. The logo leads back to Projects in all of them.
 *
 * Everything about the signed-in person arrives as props, so the header holds no session logic of its own.
 */
import type { ReactNode } from 'react';

import { Button } from '@/ui/Button';
import { LogoMark } from '@/ui/Icon';
import { Menu, type MenuItem } from '@/ui/Menu';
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

/** The article a screen is about, as the header shows it next to the project's name. */
export interface HeaderArticle {
  id: string;
  /** A title, or a control that renames; the header only gives it its place. */
  title: ReactNode;
  /** The project's articles to move to, and a way to make another: the switcher's menu, and a phone's menu. */
  switch: readonly MenuItem[];
  /** Why another article could not be made, until the next attempt. */
  problem: string | null;
  /** A menu that lists the articles was opened: the list is read again, since another tab may have changed it. */
  onSwitchOpen?: () => void;
}

export interface HeaderProject {
  id: string;
  /** The project's name; it leads to the project's page. */
  name: string;
  /** Set on the screens of one article. */
  article?: HeaderArticle;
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
  /** Moves to another page from the header's links and menu; a screen that must finish something first says how. */
  goTo?: (to: string) => void;
}

const MAIN_NAV: readonly NavTabItem[] = [
  { to: '/projects', label: 'Projects' },
  { to: '/settings/model', label: 'Settings', match: '/settings' },
];

function projectNav({ id: projectId, article }: HeaderProject): NavTabItem[] {
  return [
    { to: buildPath('/projects/:projectId', { projectId }), label: 'Articles', exact: true },
    { to: buildPath('/projects/:projectId/sources', { projectId }), label: 'Sources' },
    ...(article ? [{ to: buildPath('/projects/:projectId/articles/:articleId/editor', { projectId, articleId: article.id }), label: 'Editor' }] : []),
  ];
}

/** The project's name, and on an article's screen the article's title after it. */
function Names({ project, goTo }: { project: HeaderProject; goTo: AppHeaderProps['goTo'] }) {
  const { name, article } = project;
  return (
    <span className="app-header__names">
      {name === '' ? null : (
        <Link to={buildPath('/projects/:projectId', { projectId: project.id })} goTo={goTo} className="app-header__project-link" title={name}>
          {name}
        </Link>
      )}
      {article ? (
        <>
          {name === '' ? null : <span className="app-header__crumb" aria-hidden="true">›</span>}
          <span className="app-header__article-title">{article.title}</span>
        </>
      ) : null}
    </span>
  );
}

/** Outside the names, which cut what does not fit and so would cut the menu's list as well. */
function Switcher({ article }: { article: HeaderArticle }) {
  return <Menu label="Switch article" glyph="▾" items={article.switch} className="app-header__switcher" onOpen={article.onSwitchOpen} />;
}

function Brand({ goTo }: { goTo: AppHeaderProps['goTo'] }) {
  return (
    <Link to="/projects" goTo={goTo} className="app-header__brand">
      <LogoMark />
      <span className="app-header__wordmark">GroundScribe</span>
    </Link>
  );
}

function WideHeader({ user, onSignOut, project, actions, goTo }: AppHeaderProps) {
  if (project) {
    return (
      <header className="app-header app-header--project">
        <Brand goTo={goTo} />
        <Names project={project} goTo={goTo} />
        {project.article ? <Switcher article={project.article} /> : null}
        <NavTabs label="Project" items={projectNav(project)} goTo={goTo} />
        <div className="app-header__end">
          {actions ?? (
            <>
              <Link to="/settings/model" goTo={goTo} className="app-header__quiet-link">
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
      <Brand goTo={goTo} />
      <NavTabs label="Main" items={MAIN_NAV} goTo={goTo} />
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

function CompactHeader({ onSignOut, project, compact, menuItems, goTo, phone }: AppHeaderProps & { phone: boolean }) {
  return (
    <header className={phone ? 'app-header app-header--compact app-header--phone' : 'app-header app-header--compact'}>
      <Link to="/projects" goTo={goTo} className="app-header__brand" aria-label="GroundScribe, all projects">
        <LogoMark />
        {/* Outside a project there is no title to make room for. */}
        {project ? null : <span className="app-header__wordmark">GroundScribe</span>}
      </Link>
      {project ? <Names project={project} goTo={goTo} /> : <span className="app-header__gap" />}
      {project?.article && !phone ? <Switcher article={project.article} /> : null}
      {phone ? null : <NavTabs label={project ? 'Project' : 'Main'} items={project ? projectNav(project) : MAIN_NAV} goTo={goTo} />}
      <div className="app-header__end">
        {compact}
        <HeaderMenu onSignOut={onSignOut} project={project} showsProjectTabs={!phone} extra={menuItems} goTo={goTo} />
      </div>
    </header>
  );
}

export function AppHeader(props: AppHeaderProps) {
  const width = useWindowWidth();
  return width === 'wide' ? <WideHeader {...props} /> : <CompactHeader {...props} phone={width === 'phone'} />;
}
