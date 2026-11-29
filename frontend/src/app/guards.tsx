/**
 * Who may see which screen, and where everybody else is sent.
 *
 * Every route is wrapped in one `Guard`. The decision is a pure function of the
 * session and the address, so the whole table of redirects can be read, and
 * tested, in one place.
 */
import type { ReactNode } from 'react';

import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';
import { Spinner } from '@/ui/Spinner';

import { NotFoundScreen } from './NotFound';
import { PageTitle, Redirect, useRoute } from './router';
import { isAdministrator, useSession, type Session } from './session';

import './guards.css';

/**
 * - `user`: anyone signed in.
 * - `admin`: administrators; everyone else signed in is told the page does not exist.
 * - `guest`: the sign-in screen, which a signed-in person has no use for.
 * - `first-run`: the screen that creates the first account, open only until one exists.
 * - `anyone`: a one-time link, which works signed in or not.
 */
export type Audience = 'user' | 'admin' | 'guest' | 'first-run' | 'anyone';

export const HOME = '/projects';
const START = '/';
const SIGN_IN = '/sign-in';
const FIRST_RUN = '/setup';

/** Whether the History API would take the address: it parses, and it stays on this origin. */
function staysHere(candidate: string): boolean {
  try {
    return new URL(candidate, window.location.origin).origin === window.location.origin;
  } catch {
    return false;
  }
}

/**
 * Only a path inside the application is accepted as somewhere to return to.
 *
 * `next` is whatever a link said, so it is checked as the browser will read
 * it: a URL parser drops tabs and line breaks and reads `\` as `/`, which
 * turns `/<tab>/example.com` into another site.
 */
function safeReturnPath(candidate: string | null): string | null {
  if (!candidate || !candidate.startsWith('/') || candidate.startsWith('//')) return null;
  if (/[\u0000-\u0020\u007f\\]/.test(candidate)) return null;
  if (candidate.startsWith(SIGN_IN)) return null;
  return staysHere(candidate) ? candidate : null;
}

/** Where sign-in leads: back to where the person was, or home. */
export function returnPath(search: string): string {
  return safeReturnPath(new URLSearchParams(search).get('next')) ?? HOME;
}

/** The sign-in address that remembers `from`. The start address and the list of projects are not worth remembering. */
export function signInPath(from: string): string {
  const next = safeReturnPath(from);
  return next && next !== HOME && next !== START ? `${SIGN_IN}?next=${encodeURIComponent(next)}` : SIGN_IN;
}

type Who = Pick<Session, 'setupRequired' | 'user' | 'departure'>;

/** The address this person should be at instead, or `null` when they may stay. */
export function redirectFor(audience: Audience, who: Who, address: string, search: string): string | null {
  if (who.setupRequired) return audience === 'first-run' ? null : FIRST_RUN;
  switch (audience) {
    case 'anyone':
      return null;
    case 'first-run':
      return who.user ? HOME : SIGN_IN;
    case 'guest':
      return who.user ? returnPath(search) : null;
    case 'user':
    case 'admin':
      if (who.user) return null;
      // Someone who chose to sign out is not sent back to the page they left.
      return who.departure === 'signed-out' ? SIGN_IN : signInPath(address);
  }
}

function Starting() {
  return (
    <div className="guard-state">
      <Spinner label="Loading" showLabel />
    </div>
  );
}

function Unavailable({ reason, onRetry }: { reason: string; onRetry: () => void }) {
  return (
    <main id="main" className="guard-state">
      <PageTitle title="Could not start" />
      <div role="alert">
        <EmptyState
          title="GroundScribe could not start"
          headingLevel={1}
          description={reason}
          action={
            <Button variant="outline" onClick={onRetry}>
              Try again
            </Button>
          }
        />
      </div>
    </main>
  );
}

export function Guard({ audience, children }: { audience: Audience; children: ReactNode }) {
  const session = useSession();
  const { pathname, search, title } = useRoute();

  if (session.status === 'loading') return <Starting />;
  if (session.status === 'error') {
    return <Unavailable reason={session.error ?? ''} onRetry={session.retry} />;
  }

  const target = redirectFor(audience, session, `${pathname}${search}`, search);
  if (target !== null) return <Redirect to={target} />;
  if (audience === 'admin' && !isAdministrator(session.user)) return <NotFoundScreen />;
  return (
    <>
      <PageTitle title={title} />
      {children}
    </>
  );
}
