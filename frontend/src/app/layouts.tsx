/** The three page frames every screen sits in. */
import type { ReactNode } from 'react';

import { LogoMark } from '@/ui/Icon';
import { NavTabs, type NavTabItem } from '@/ui/Tabs';

import { AppHeader, type AppHeaderProps } from './AppHeader';

import './layouts.css';

export interface PageLayoutProps extends AppHeaderProps {
  /** Maximum content width in CSS pixels. */
  width?: number;
  children: ReactNode;
}

/** The header above a centred column. */
export function PageLayout({ width = 1160, children, ...header }: PageLayoutProps) {
  return (
    <div className="page">
      <AppHeader {...header} />
      <main className="page__content" style={{ maxWidth: width }}>
        {children}
      </main>
    </div>
  );
}

const SETTINGS_NAV: readonly NavTabItem[] = [
  { to: '/settings/model', label: 'Model connection' },
  { to: '/settings/password', label: 'Password' },
  { to: '/settings/sessions', label: 'Active sessions' },
];

export interface SettingsLayoutProps extends Pick<AppHeaderProps, 'user' | 'onSignOut'> {
  children: ReactNode;
  /** Explanatory cards to the right of the main column. */
  aside?: ReactNode;
}

/** The header, the settings menu on the left, and the chosen settings page. */
export function SettingsLayout({ user, onSignOut, children, aside }: SettingsLayoutProps) {
  return (
    <div className="page">
      <AppHeader user={user} onSignOut={onSignOut} />
      <div className="page__content settings">
        <div className="settings__nav">
          <NavTabs label="Settings" variant="menu" items={SETTINGS_NAV} />
        </div>
        <main className="settings__main">{children}</main>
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
  /** The form. */
  children: ReactNode;
}

/** The brand panel beside a centred form, for sign-in and the setup screens. */
export function AuthLayout({ eyebrow, heading, lead, footer, children }: AuthLayoutProps) {
  return (
    <div className="auth">
      <section className="auth__brand">
        <div className="auth__orb" aria-hidden="true" />
        <div className="auth__marker" aria-hidden="true" />
        <div className="auth__rings" aria-hidden="true" />
        <div className="auth__logo">
          <LogoMark size={26} inverse />
          <span>GroundScribe</span>
        </div>
        <div className="auth__pitch">
          {eyebrow ? <span className="auth__eyebrow">{eyebrow}</span> : null}
          <h1 className="auth__heading">{heading}</h1>
          <p className="auth__lead">{lead}</p>
        </div>
        {footer ? <div className="auth__footer">{footer}</div> : null}
      </section>
      <main className="auth__main">
        <div className="auth__form">{children}</div>
      </main>
    </div>
  );
}
