/** The three page frames every screen sits in. */
import type { ReactNode } from 'react';

import { Banner } from '@/ui/Banner';
import { LogoMark } from '@/ui/Icon';
import { NavTabs, type NavTabItem } from '@/ui/Tabs';
import { useWindowWidth } from '@/ui/useWindowWidth';

import { AppHeader, type AppHeaderProps } from './AppHeader';
import { isAdministrator, useSession } from './session';

import './layouts.css';

type HeaderSlots = Pick<AppHeaderProps, 'project' | 'actions' | 'compact' | 'menuItems' | 'goTo'>;

/**
 * The header, told who is signed in. Every framed screen shows the same person.
 * The header's menu can start another article, and its failure is said under it.
 */
function SessionHeader(props: HeaderSlots) {
  const { user, signOut } = useSession();
  const problem = props.project?.article?.problem ?? null;
  return (
    <>
      <AppHeader
        {...props}
        user={user ? { displayName: user.display_name, isAdmin: isAdministrator(user) } : undefined}
        onSignOut={() => void signOut()}
      />
      {problem === null ? null : (
        <Banner tone="error" title="A new article could not be made." className="page__problem">
          {problem}
        </Banner>
      )}
    </>
  );
}

/** Signing out is the one header action that can fail, so its failure is said under the header. */
function SignOutProblem() {
  const { signOutError } = useSession();
  if (signOutError === null) return null;
  return (
    <Banner tone="error" title="You are still signed in." className="page__problem">
      {signOutError}
    </Banner>
  );
}

export interface PageLayoutProps extends Pick<AppHeaderProps, 'project' | 'actions'> {
  /** Maximum content width in CSS pixels. */
  width?: number;
  children: ReactNode;
}

/** The header above a centred column. */
export function PageLayout({ width = 1160, children, ...header }: PageLayoutProps) {
  return (
    <div className="page">
      <SessionHeader {...header} />
      <SignOutProblem />
      <main id="main" className="page__content" style={{ maxWidth: width }}>
        {children}
      </main>
    </div>
  );
}

export interface WorkspaceLayoutProps extends HeaderSlots {
  /** The column on the left of the work; a phone has no room for it, so it is left out there. */
  rail: ReactNode;
  /** The rail is folded into a thin strip. */
  railFolded?: boolean;
  /** A column on the right of the work, for what is open beside it. It is left out when there is none. */
  detail?: ReactNode;
  children: ReactNode;
}

/** The project's header above the rail and the work, which fill the window and scroll on their own. */
export function WorkspaceLayout({ rail, railFolded = false, detail, children, ...header }: WorkspaceLayoutProps) {
  const phone = useWindowWidth() === 'phone';
  return (
    <div className="page page--workspace">
      <SessionHeader {...header} />
      <SignOutProblem />
      <div className="workspace">
        {phone ? null : <aside className={railFolded ? 'workspace__rail workspace__rail--folded' : 'workspace__rail'}>{rail}</aside>}
        <main id="main" className="workspace__main">
          {children}
        </main>
        {detail}
      </div>
    </div>
  );
}

export interface SplitLayoutProps extends Pick<AppHeaderProps, 'project' | 'actions'> {
  /** The list on the left; with a narrow window it goes above the work instead of beside it. */
  list: ReactNode;
  children: ReactNode;
}

/** The project header above a list and the work it leads to; the page scrolls as a whole. */
export function SplitLayout({ list, children, ...header }: SplitLayoutProps) {
  return (
    <div className="page">
      <SessionHeader {...header} />
      <SignOutProblem />
      <div className="split">
        <aside className="split__list">{list}</aside>
        <main id="main" className="split__main">
          {children}
        </main>
      </div>
    </div>
  );
}

const SETTINGS_NAV: readonly NavTabItem[] = [
  { to: '/settings/model', label: 'Model connection' },
  { to: '/settings/password', label: 'Password' },
  { to: '/settings/sessions', label: 'Active sessions' },
  { to: '/settings/access-keys', label: 'Access keys' },
  { to: '/settings/model-calls', label: 'Model calls' },
];

const ACCOUNTS_NAV: NavTabItem = { to: '/settings/accounts', label: 'Accounts' };

export interface SettingsLayoutProps {
  children: ReactNode;
  /** Explanatory cards to the right of the main column. */
  aside?: ReactNode;
}

/** The header, the settings menu on the left (Accounts only for an administrator), and the chosen settings page. */
export function SettingsLayout({ children, aside }: SettingsLayoutProps) {
  const { user } = useSession();
  const items = isAdministrator(user) ? [...SETTINGS_NAV, ACCOUNTS_NAV] : SETTINGS_NAV;
  return (
    <div className="page">
      <SessionHeader />
      <SignOutProblem />
      <div className="page__content settings">
        <div className="settings__nav">
          <NavTabs label="Settings" variant="menu" items={items} />
        </div>
        <main id="main" className="settings__main">{children}</main>
        {aside ? <aside className="settings__aside">{aside}</aside> : null}
      </div>
    </div>
  );
}

export interface AuthLayoutProps {
  /** Small capitals above the heading, e.g. "First run". */
  eyebrow?: ReactNode;
  /** The large line on the brand panel. */
  heading: ReactNode;
  /** A sentence or two under the heading. */
  lead: ReactNode;
  /** The bottom of the brand panel, under a rule. */
  footer?: ReactNode;
  /** Maximum width of the form column in CSS pixels. */
  width?: number;
  /** The form. */
  children: ReactNode;
}

/** The brand panel beside a centred form, for sign-in and the setup screens. */
export function AuthLayout({ eyebrow, heading, lead, footer, width = 440, children }: AuthLayoutProps) {
  return (
    <div className="auth">
      {/* A banner, so that everything on the page is inside a landmark. */}
      <header className="auth__brand">
        <div className="auth__orb" aria-hidden="true" />
        <div className="auth__marker" aria-hidden="true" />
        <div className="auth__rings" aria-hidden="true" />
        <div className="auth__logo">
          <LogoMark size={26} inverse />
          <span>GroundScribe</span>
        </div>
        <div className="auth__pitch">
          {eyebrow ? <span className="auth__eyebrow">{eyebrow}</span> : null}
          <p className="auth__heading">{heading}</p>
          <p className="auth__lead">{lead}</p>
        </div>
        {footer ? <div className="auth__footer">{footer}</div> : null}
      </header>
      <main id="main" className="auth__main">
        <div className="auth__form" style={{ maxWidth: width }}>
          {children}
        </div>
      </main>
    </div>
  );
}
