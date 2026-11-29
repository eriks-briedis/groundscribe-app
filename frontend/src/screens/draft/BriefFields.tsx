import type { ChangeEvent } from 'react';

import type { DraftLength } from '@/api/draft';
import { RadioGroup, type RadioOption } from '@/ui/Radio';
import { TextArea } from '@/ui/TextArea';
import { TextField } from '@/ui/TextField';

import type { Form } from '../shared/useForm';

import type { BriefField } from './briefValues';

const LENGTHS: readonly RadioOption<DraftLength>[] = [
  { value: 'short', label: 'Short, up to 600 words' },
  { value: 'medium', label: 'Medium, up to 1,200 words' },
  { value: 'long', label: 'Long, up to 2,000 words' },
];

/** The questions of the brief, in the order a writer answers them. */
export function BriefFields({ form }: { form: Form<BriefField> }) {
  const bind = (name: BriefField) => {
    const { value, error } = form.field(name);
    return { name, value, error, onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => form.setValue(name, event.target.value) };
  };

  return (
    <>
      <TextArea
        label="What should the article say?"
        rows={5}
        placeholder="The points to make, in any order. Rough notes are fine."
        autoFocus
        {...bind('pointers')}
      />
      <TextArea
        label="Your own reactions and experiences"
        optional
        rows={3}
        hint="Written as your view, not as a finding from the sources."
        {...bind('notes')}
      />
      <TextField label="Intended reader" optional {...bind('reader')} />
      <RadioGroup
        legend="Approximate length"
        options={LENGTHS}
        value={form.values.length as DraftLength}
        onChange={(length) => form.setValue('length', length)}
        name="length"
      />
      <TextArea label="Voice guidance" optional rows={2} {...bind('voice')} />
    </>
  );
}
