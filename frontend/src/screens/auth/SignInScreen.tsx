import { useState } from 'react';

import { signIn } from '@/api/auth';
import { ApiError } from '@/api/client';
import { AuthLayout } from '@/app/layouts';
import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { PasswordField } from '@/ui/PasswordField';
import { TextField } from '@/ui/TextField';

import { FormRefusal } from '../shared/FormRefusal';
import { useForm } from '../shared/useForm';

import { PRODUCT_PANEL } from './panels';
import { countdownText, useCountdown } from './useCountdown';

import './auth.css';

const PAUSED = 429;

/** A sign-in the server has paused: what it said, and when the pause ends. */
interface Pause {
  message: string;
  until: number | null;
}

function PauseNotice({ pause, onOver }: { pause: Pause; onOver: () => void }) {
  const seconds = useCountdown(pause.until);
  const over = pause.until !== null && seconds === 0;

  return (
    <div className="auth-lockout">
      {over ? (
        <Banner tone="info" onDismiss={onOver}>
          Sign-in is open again.
        </Banner>
      ) : (
        <Banner tone="error">{pause.message}</Banner>
      )}
      {/* Outside the alert, so a screen reader is not interrupted every second. */}
      {pause.until !== null && !over ? (
        <p className="auth-lockout__timer" role="timer">
          Sign-in opens again in {countdownText(seconds)}.
        </p>
      ) : null}
    </div>
  );
}

function HelpNotes() {
  return (
    <dl className="auth-notes">
      <div>
        <dt>New here?</dt>
        <dd>
          Open the one-time setup link your administrator gave you. It lets you choose your
          password.
        </dd>
      </div>
      <div>
        <dt>Forgot your password?</dt>
        <dd>
          Ask an administrator for a reset link. A reset signs you out everywhere. This server
          sends no email.
        </dd>
      </div>
      <div>
        <dt>Too many wrong attempts</dt>
        <dd>Sign-in for the account pauses for a while, then opens again by itself.</dd>
      </div>
    </dl>
  );
}

export function SignInScreen() {
  const session = useSession();
  const [pause, setPause] = useState<Pause | null>(null);

  const form = useForm<'login' | 'password'>({
    initial: { login: '', password: '' },
    validate: (values) => ({
      login: values.login.trim() === '' ? 'Enter your sign-in name.' : undefined,
      password: values.password === '' ? 'Enter your password.' : undefined,
    }),
    send: async ({ login, password }) => {
      setPause(null);
      try {
        // The guard sees the signed-in person and takes them where they were going.
        session.signedIn(await signIn(login.trim(), password));
      } catch (problem) {
        if (!(problem instanceof ApiError) || problem.status !== PAUSED) throw problem;
        setPause({
          message: problem.detail,
          until: problem.retryAfter === null ? null : Date.now() + problem.retryAfter * 1000,
        });
      }
    },
    // The server never says which of the two was wrong, so neither field is marked.
    place: () => null,
    focusOnRefusal: 'password',
  });

  return (
    <AuthLayout {...PRODUCT_PANEL} width={420}>
      <form ref={form.ref} className="auth-form" onSubmit={form.onSubmit} noValidate>
        <h1>Sign in</h1>
        {session.departure === 'lapsed' ? (
          <Banner tone="info">Your session ended. Sign in to carry on where you were.</Banner>
        ) : null}
        <TextField
          label="Sign-in name"
          size="lg"
          placeholder="writer"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          autoFocus
          required
          {...form.field('login')}
        />
        <PasswordField label="Password" size="lg" required {...form.field('password')} />
        {pause ? <PauseNotice pause={pause} onOver={() => setPause(null)} /> : null}
        <FormRefusal message={form.refusal} />
        <Button type="submit" variant="primary" size="xl" block disabled={form.sending}>
          {form.sending ? 'Signing in…' : 'Sign in'}
        </Button>
        <HelpNotes />
      </form>
    </AuthLayout>
  );
}
