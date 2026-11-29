import { createAccount, type IssuedLink } from '@/api/admin';
import type { Role } from '@/api/auth';
import { Button } from '@/ui/Button';
import { RadioGroup, type RadioOption } from '@/ui/Radio';
import { TextField } from '@/ui/TextField';

import { displayNameProblem, loginProblem } from '../../auth/rules';
import { FormRefusal } from '../../shared/FormRefusal';
import { useForm } from '../../shared/useForm';

const ROLES: readonly RadioOption<Role>[] = [
  {
    value: 'user',
    label: 'User',
    description: 'Writes, owns their own projects and model connection.',
  },
  {
    value: 'administrator',
    label: 'Administrator',
    description: 'Also manages accounts. No extra access to content.',
  },
];

const NAME_TAKEN = 409;

export function CreateAccountForm({ onCreated }: { onCreated: (issued: IssuedLink) => void }) {
  const form = useForm({
    // Most accounts are for writers, so that is the role already chosen.
    initial: { display_name: '', login: '', role: 'user' },
    validate: (values) => ({
      display_name: displayNameProblem(values.display_name),
      login: loginProblem(values.login),
    }),
    send: async ({ display_name, login, role }) => {
      const issued = await createAccount({ display_name, login, role: role as Role });
      form.reset();
      onCreated(issued);
    },
    place: (problem) => {
      if (problem.status === NAME_TAKEN) return 'login';
      return problem.field === 'display_name' || problem.field === 'login' ? problem.field : null;
    },
  });

  return (
    <form
      ref={form.ref}
      className="card form-card create-account"
      aria-labelledby="create-account-title"
      onSubmit={form.onSubmit}
      noValidate
    >
      <h2 id="create-account-title">Create account</h2>
      <TextField label="Display name" placeholder="Writer" required {...form.field('display_name')} />
      <TextField
        label="Sign-in name"
        placeholder="writer"
        autoCapitalize="none"
        autoComplete="off"
        spellCheck={false}
        required
        {...form.field('login')}
      />
      <RadioGroup<Role>
        legend="Role"
        variant="card"
        name="role"
        options={ROLES}
        value={form.values.role as Role}
        onChange={(value) => form.setValue('role', value)}
      />
      <FormRefusal message={form.refusal} />
      <Button type="submit" variant="primary" size="lg" block disabled={form.sending}>
        {form.sending ? 'Creating…' : 'Create account'}
      </Button>
    </form>
  );
}
