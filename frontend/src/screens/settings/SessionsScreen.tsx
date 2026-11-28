import { useState } from 'react';

import { listSessions, revokeOtherSessions, revokeSession, type Session } from '@/api/auth';
import { ApiError } from '@/api/client';
import { SettingsLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';
import { Badge } from '@/ui/Badge';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { RelativeTime } from '../shared/RelativeTime';

import '../shared/screen.css';
import './settings.css';

function SessionsAside() {
  return (
    <>
      <section className="card aside-card">
        <h2>When sessions end by themselves</h2>
        <ul>
          <li>After a period without use</li>
          <li>When you change your password, except the session you did it from</li>
          <li>When an administrator resets your password or disables the account</li>
        </ul>
      </section>
      <section className="card aside-card">
        <h2>Work in progress is safe</h2>
        <p>
          Drafts autosave on the server. A session that ends loses nothing you had already typed
          and saved. Checks and edits it started still belong to your account only.
        </p>
      </section>
    </>
  );
}

interface SessionRowProps {
  session: Session;
  disabled: boolean;
  onSignOut: (session: Session) => void;
}

function SessionRow({ session, disabled, onSignOut }: SessionRowProps) {
  return (
    <li data-current={session.current ? '' : undefined}>
      <div className="session-list__about">
        <span className="session-list__label">{session.label}</span>
        <span className="session-list__times">
          Signed in <RelativeTime at={session.created_at} /> ·{' '}
          {session.current ? (
            'active now'
          ) : (
            <>
              last active <RelativeTime at={session.last_seen_at} />
            </>
          )}
        </span>
      </div>
      {session.current ? (
        <Badge tone="primary" variant="pill">
          This session
        </Badge>
      ) : (
        <Button
          variant="secondary"
          disabled={disabled}
          aria-label={`Sign out ${session.label}`}
          onClick={() => onSignOut(session)}
        >
          Sign out
        </Button>
      )}
    </li>
  );
}

function endedText(count: number): string {
  return count === 1 ? 'Signed out 1 other session.' : `Signed out ${count} other sessions.`;
}

export function SessionsScreen() {
  const sessions = useResource(listSessions, []);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const others = (sessions.data ?? []).filter((session) => !session.current).length;

  /** Run one sign-out, say how it went, and show the list as it now is. */
  const act = async (command: () => Promise<string>) => {
    setBusy(true);
    setNotice(null);
    setProblem(null);
    try {
      setNotice(await command());
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
    } finally {
      setBusy(false);
      sessions.reload();
    }
  };

  const signOutOne = (session: Session) =>
    void act(async () => {
      await revokeSession(session.id);
      return `Signed out ${session.label}.`;
    });

  const signOutOthers = () => void act(async () => endedText(await revokeOtherSessions()));

  return (
    <SettingsLayout aside={<SessionsAside />}>
      <div className="sessions-head">
        <header className="screen-head">
          <h1 className="page-title">Active sessions</h1>
          <p className="screen-lead">
            Every place your account is signed in. Signing one out takes effect at once.
          </p>
        </header>
        <Button
          variant="outline"
          size="lg"
          disabled={busy || others === 0}
          title={others === 0 ? 'This is your only session.' : undefined}
          onClick={signOutOthers}
        >
          Sign out everywhere else
        </Button>
      </div>
      {problem ? <Banner tone="error">{problem}</Banner> : null}
      {notice ? (
        <Banner tone="info" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      ) : null}
      <Loaded resource={sessions}>
        {(list) => (
          <>
            <ul className="card session-list" aria-label="Sessions">
              {list.map((session) => (
                <SessionRow
                  key={session.id}
                  session={session}
                  disabled={busy}
                  onSignOut={signOutOne}
                />
              ))}
            </ul>
            {others === 0 ? (
              <p className="muted">You are not signed in anywhere else.</p>
            ) : null}
          </>
        )}
      </Loaded>
    </SettingsLayout>
  );
}
