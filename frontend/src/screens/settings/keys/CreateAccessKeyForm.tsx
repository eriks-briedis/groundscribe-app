import { createAccessKey, type CreatedAccessKey } from '@/api/accessKeys';
import { Button } from '@/ui/Button';
import { TextField } from '@/ui/TextField';

import { FormRefusal } from '../../shared/FormRefusal';
import { useForm } from '../../shared/useForm';

const MAX_NAME_LENGTH = 80;

function nameProblem(name: string): string | undefined {
  const length = name.trim().length;
  return length >= 1 && length <= MAX_NAME_LENGTH ? undefined : `The name must be 1 to ${MAX_NAME_LENGTH} characters long.`;
}

export function CreateAccessKeyForm({ onCreated }: { onCreated: (created: CreatedAccessKey) => void }) {
  const form = useForm({
    initial: { name: '' },
    validate: (values) => ({ name: nameProblem(values.name) }),
    send: async ({ name }) => {
      const created = await createAccessKey(name);
      form.reset();
      onCreated(created);
    },
    focusOnRefusal: 'name',
  });

  return (
    <form
      ref={form.ref}
      className="card form-card create-key"
      aria-labelledby="create-key-title"
      onSubmit={form.onSubmit}
      noValidate
    >
      <h2 id="create-key-title">Make a key</h2>
      <TextField
        label="Name"
        hint="Say where the key will be used, for example Laptop."
        placeholder="Laptop"
        autoComplete="off"
        required
        {...form.field('name')}
      />
      <FormRefusal message={form.refusal} />
      <div>
        <Button type="submit" variant="primary" size="lg" disabled={form.sending}>
          {form.sending ? 'Making…' : 'Make key'}
        </Button>
      </div>
    </form>
  );
}
