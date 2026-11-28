import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Checkbox } from './Checkbox';
import { Radio, RadioGroup } from './Radio';

describe('Checkbox', () => {
  it('toggles from its label and announces its description', async () => {
    const onChange = vi.fn();
    render(
      <Checkbox
        label="old-draft.docx"
        description="As a writing example for voice, not as evidence."
        onChange={(event) => onChange(event.target.checked)}
      />,
    );

    const box = screen.getByRole('checkbox', { name: 'old-draft.docx' });
    expect(box).toHaveAccessibleDescription('As a writing example for voice, not as evidence.');

    await userEvent.click(screen.getByText('old-draft.docx'));

    expect(box).toBeChecked();
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it('cannot be toggled when disabled', async () => {
    render(<Checkbox label="design-doc-v3.pdf" disabled />);

    await userEvent.click(screen.getByText('design-doc-v3.pdf'));

    expect(screen.getByRole('checkbox')).not.toBeChecked();
  });
});

describe('Radio', () => {
  it('is a labelled radio, optionally drawn as a card', () => {
    render(<Radio name="pick" value="a" label="design-doc-v3.pdf · page 9" card readOnly />);

    const radio = screen.getByRole('radio', { name: 'design-doc-v3.pdf · page 9' });
    expect(radio.closest('label')).toHaveClass('choice--card');
  });
});

function Reasons() {
  const [value, setValue] = useState<'source' | 'evidence' | 'other' | null>('source');
  return (
    <RadioGroup
      legend="Why does the sentence stay?"
      hint="Kept in the history."
      value={value}
      onChange={setValue}
      options={[
        { value: 'source', label: 'The source is wrong or out of date' },
        { value: 'evidence', label: 'I have evidence that I cannot add as a source' },
        { value: 'other', label: 'Something else' },
      ]}
    />
  );
}

describe('RadioGroup', () => {
  it('groups its options under the legend', () => {
    render(<Reasons />);

    const group = screen.getByRole('group', { name: 'Why does the sentence stay?' });
    expect(group).toHaveAccessibleDescription('Kept in the history.');
    expect(screen.getAllByRole('radio')).toHaveLength(3);
    expect(screen.getByRole('radio', { name: 'The source is wrong or out of date' })).toBeChecked();
  });

  it('changes the choice on click and with the arrow keys', async () => {
    render(<Reasons />);

    await userEvent.click(screen.getByRole('radio', { name: 'Something else' }));
    expect(screen.getByRole('radio', { name: 'Something else' })).toBeChecked();

    await userEvent.keyboard('{ArrowUp}');
    expect(
      screen.getByRole('radio', { name: 'I have evidence that I cannot add as a source' }),
    ).toBeChecked();
  });
});
