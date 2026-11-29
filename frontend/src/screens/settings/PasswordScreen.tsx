import { useState } from 'react';

import { changePassword } from '@/api/auth';
import { SettingsLayout } from '@/app/layouts';
import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { PasswordField } from '@/ui/PasswordField';

import { newPasswordProblem, repeatProblem } from '../auth/rules';
import { FormRefusal } from '../shared/FormRefusal';
import { useForm } from '../shared/useForm';

import '../shared/screen.css';
import './settings.css';

const WRONG_CURRENT_PASSWORD = 400;
const REFUSED_NEW_PASSWORD = 422;

function PasswordAside() {
  return (
    <>
      <section className="card aside-card">
        <h2>Forgot the current password?</h2>
        <p>
          Ask an administrator for a one-time reset link. Using it signs you out everywhere and
          lets you choose a new password. This server sends no email.
        </p>
      </section>
      <section className="card aside-card">
        <h2>What an administrator can do</h2>
        <p>
          Reset your password or disable the account. They cannot read your password, your
          articles, your sources or your model key.
        </p>
      </section>
    </>
  );
}

export function PasswordScreen() {
  const { user } = useSession();
  const login = user?.login ?? '';
  const [changed, setChanged] = useState(false);

  const form = useForm({
    initial: { current_password: '', new_password: '', repeat: '' },
    validate: (values) => ({
      current_password: values.current_password === '' ? 'Enter your current password.' : undefined,
      new_password: newPasswordProblem(values.new_password, login),
      repeat: repeatProblem(values.new_password, values.repeat),
    }),
    send: async ({ current_password, new_password }) => {
      setChanged(false);
      await changePassword(current_password, new_password);
      form.reset();
      setChanged(true);
    },
    place: (problem) => {
      if (problem.status === WRONG_CURRENT_PASSWORD) return 'current_password';
      if (problem.status === REFUSED_NEW_PASSWORD) return 'new_password';
      return null;
    },
  });

  return (
    <SettingsLayout aside={<PasswordAside />}>
      <header className="screen-head">
        <h1 className="page-title">Password</h1>
        <p className="screen-lead">
          Signed in as <span className="mono">{login}</span>. Only you can change this password.
        </p>
      </header>
      <form
        ref={form.ref}
        className="card form-card password-form"
        onSubmit={form.onSubmit}
        noValidate
      >
        {changed ? (
          <Banner tone="info" title="Password changed." onDismiss={() => setChanged(false)}>
            Your other sessions were signed out. This one stays signed in.
          </Banner>
        ) : null}
        {/* Not shown; it tells a password manager which account the new password belongs to. */}
        <input type="text" name="username" autoComplete="username" value={login} readOnly hidden />
        <PasswordField
          label="Current password"
          autoComplete="current-password"
          autoFocus
          required
          {...form.field('current_password')}
        />
        <PasswordField
          label="New password"
          autoComplete="new-password"
          hint="Use a long passphrase of at least 12 characters. Only a salted hash is stored."
          required
          {...form.field('new_password')}
        />
        <PasswordField
          label="Repeat new password"
          autoComplete="new-password"
          required
          {...form.field('repeat')}
        />
        <FormRefusal message={form.refusal} />
        <div className="password-form__submit">
          <Button type="submit" variant="primary" size="lg" disabled={form.sending}>
            {form.sending ? 'Changing…' : 'Change password'}
          </Button>
          <span className="password-form__note">
            Your other sessions are signed out. This one stays signed in.
          </span>
        </div>
      </form>
    </SettingsLayout>
  );
}
