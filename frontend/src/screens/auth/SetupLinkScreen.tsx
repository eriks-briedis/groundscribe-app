/**
 * A one-time link: a new account choosing its first password, or an existing
 * one choosing a new password after a reset.
 */
import { getSetupLink, redeemSetupLink, type SetupLink } from '@/api/auth';
import { HOME } from '@/app/guards';
import { AuthLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';
import { navigate } from '@/app/router';
import { useSession } from '@/app/session';
import { Button } from '@/ui/Button';
import { PasswordField } from '@/ui/PasswordField';

import { FormRefusal } from '../shared/FormRefusal';
import { useForm } from '../shared/useForm';

import { PRODUCT_PANEL } from './panels';
import { newPasswordProblem, repeatProblem } from './rules';

import './auth.css';

const GONE = 404;

const WORDING: Record<SetupLink['purpose'], { title: string; lead: string; submit: string }> = {
  setup: {
    title: 'Set up your account',
    lead: 'Choose the password you will sign in with.',
    submit: 'Set password and sign in',
  },
  reset: {
    title: 'Choose a new password',
    lead: 'Your old password stops working, and you are signed out everywhere else.',
    submit: 'Change password and sign in',
  },
};

function DeadLink({ reason }: { reason: string }) {
  return (
    <div className="auth-form" role="alert">
      <div className="auth-intro">
        <h1>This link does not work</h1>
        <p>{reason}</p>
        <p>
          Ask an administrator for a new link. Each link works once, and the server sends no
          email.
        </p>
      </div>
      <Button href="/sign-in" variant="outline" size="xl" block>
        Go to sign in
      </Button>
    </div>
  );
}

function ChoosePassword({ token, link }: { token: string; link: SetupLink }) {
  const session = useSession();
  const wording = WORDING[link.purpose];

  const form = useForm({
    initial: { password: '', repeat: '' },
    validate: (values) => ({
      password: newPasswordProblem(values.password, link.login),
      repeat: repeatProblem(values.password, values.repeat),
    }),
    send: async ({ password }) => {
      session.signedIn(await redeemSetupLink(token, password));
      navigate(HOME, { replace: true });
    },
    // Whatever the server refuses here, the password is the only thing that was sent.
    place: (problem) => (problem.status === 422 ? 'password' : null),
  });

  return (
    <form ref={form.ref} className="auth-form" onSubmit={form.onSubmit} noValidate>
      <div className="auth-intro">
        <h1>{wording.title}</h1>
        <p>
          This link is for <strong>{link.display_name}</strong>, sign-in name{' '}
          <span className="mono">{link.login}</span>. {wording.lead}
        </p>
      </div>
      {/* Not shown; it tells a password manager which account the new password belongs to. */}
      <input type="text" name="username" autoComplete="username" value={link.login} readOnly hidden />
      <PasswordField
        label="Password"
        size="lg"
        autoComplete="new-password"
        autoFocus
        hint="Use a long passphrase of at least 12 characters. Only a salted hash is stored."
        required
        {...form.field('password')}
      />
      <PasswordField
        label="Repeat password"
        size="lg"
        autoComplete="new-password"
        required
        {...form.field('repeat')}
      />
      <FormRefusal message={form.refusal} />
      <Button type="submit" variant="primary" size="xl" block disabled={form.sending}>
        {form.sending ? 'Saving…' : wording.submit}
      </Button>
    </form>
  );
}

export function SetupLinkScreen({ token }: { token: string }) {
  const link = useResource(() => getSetupLink(token), [token]);

  return (
    <AuthLayout {...PRODUCT_PANEL}>
      {link.errorStatus === GONE ? (
        <DeadLink reason={link.error ?? ''} />
      ) : (
        <Loaded resource={link}>{(found) => <ChoosePassword token={token} link={found} />}</Loaded>
      )}
    </AuthLayout>
  );
}
