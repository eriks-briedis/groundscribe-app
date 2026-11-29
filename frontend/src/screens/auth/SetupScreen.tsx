/** First run: create the administrator. Open only until an account exists. */
import { createAdministrator } from '@/api/auth';
import { ApiError } from '@/api/client';
import { AuthLayout } from '@/app/layouts';
import { useSession } from '@/app/session';
import { Button } from '@/ui/Button';
import { PasswordField } from '@/ui/PasswordField';
import { TextField } from '@/ui/TextField';

import { FormRefusal } from '../shared/FormRefusal';
import { useForm } from '../shared/useForm';

import { FIRST_RUN_PANEL } from './panels';
import { displayNameProblem, loginProblem, newPasswordProblem, repeatProblem } from './rules';

import './auth.css';

/** Somebody else created the first account while this form was open. */
const SETUP_CLOSED = 409;

export function SetupScreen() {
  const session = useSession();
  const form = useForm({
    initial: { display_name: '', login: '', password: '', repeat: '' },
    validate: (values) => ({
      display_name: displayNameProblem(values.display_name),
      login: loginProblem(values.login),
      password: newPasswordProblem(values.password, values.login),
      repeat: repeatProblem(values.password, values.repeat),
    }),
    send: async ({ display_name, login, password }) => {
      try {
        // The guard sees the new administrator and moves on to Projects.
        session.signedIn(await createAdministrator({ display_name, login, password }));
      } catch (problem) {
        // Asking again turns "setup is closed" into the sign-in screen.
        if (problem instanceof ApiError && problem.status === SETUP_CLOSED) {
          session.retry();
          return;
        }
        throw problem;
      }
    },
  });

  return (
    <AuthLayout {...FIRST_RUN_PANEL}>
      <form ref={form.ref} className="auth-form" onSubmit={form.onSubmit} noValidate>
        <div className="auth-intro">
          <h1>Create the administrator account</h1>
          <p>
            Administrators manage accounts. They do not get access to other people&apos;s articles,
            sources or model keys.
          </p>
        </div>
        <TextField
          label="Display name"
          size="lg"
          placeholder="Admin"
          autoComplete="name"
          autoFocus
          required
          {...form.field('display_name')}
        />
        <TextField
          label="Sign-in name"
          size="lg"
          placeholder="admin"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
          {...form.field('login')}
        />
        <PasswordField
          label="Password"
          size="lg"
          autoComplete="new-password"
          hint="Use a long passphrase of at least 12 characters. Only a salted hash is stored; the password never appears in logs."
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
          {form.sending ? 'Creating the account…' : 'Create administrator account'}
        </Button>
        <p className="auth-footnote">
          There is no public sign-up. After this step, new accounts are created by an
          administrator, and account recovery goes through an administrator reset.
        </p>
      </form>
    </AuthLayout>
  );
}
