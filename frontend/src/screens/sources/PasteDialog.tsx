import { useId } from 'react';

import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';
import { TextArea } from '@/ui/TextArea';
import { TextField } from '@/ui/TextField';

import { FormRefusal } from '../shared/FormRefusal';
import { useForm } from '../shared/useForm';

interface PasteDialogProps {
  /** Throws the server's refusal, which is said beside the field it names. */
  onPaste: (name: string, text: string) => Promise<void>;
  onClose: () => void;
}

/** Text that was copied from somewhere else, kept as a source of its own. */
export function PasteDialog({ onPaste, onClose }: PasteDialogProps) {
  const formId = useId();
  const form = useForm<'name' | 'text'>({
    initial: { name: 'Pasted notes', text: '' },
    validate: (values) => ({
      name: values.name.trim() ? undefined : 'Give the text a name.',
      text: values.text.trim() ? undefined : 'Paste the text to add.',
    }),
    send: async (values) => {
      await onPaste(values.name.trim(), values.text);
      onClose();
    },
  });
  const { error: textError, name: textName, value: text } = form.field('text');

  return (
    <Dialog
      open
      onClose={onClose}
      title="Paste text"
      width={640}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form={formId} variant="primary" aria-disabled={form.sending}>
            Add
          </Button>
        </>
      }
    >
      <form id={formId} ref={form.ref} className="paste-form" onSubmit={form.onSubmit} noValidate>
        <TextField label="Name" required {...form.field('name')} />
        <TextArea
          label="Text"
          rows={12}
          required
          name={textName}
          value={text}
          error={textError}
          onChange={(event) => form.setValue('text', event.target.value)}
        />
        <FormRefusal message={form.refusal} />
      </form>
    </Dialog>
  );
}
