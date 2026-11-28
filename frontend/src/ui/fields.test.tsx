import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Field } from './Field';
import { PasswordField } from './PasswordField';
import { Select } from './Select';
import { TextArea } from './TextArea';
import { TextField } from './TextField';

describe('Field', () => {
  it('ties the label, the hint and the error to the control', () => {
    render(
      <Field label="Base URL" hint="A plain API endpoint." error="Enter a URL.">
        {(control) => <input {...control} />}
      </Field>,
    );

    const input = screen.getByLabelText('Base URL');
    expect(input).toHaveAccessibleDescription('Enter a URL. A plain API endpoint.');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a URL.');
  });

  it('adds nothing a plain field does not need', () => {
    render(<Field label="Name">{(control) => <input {...control} />}</Field>);

    const input = screen.getByLabelText('Name');
    expect(input).not.toHaveAttribute('aria-describedby');
    expect(input).not.toHaveAttribute('aria-invalid');
  });

  it('marks an optional field in its label', () => {
    render(
      <Field label="API key" optional>
        {(control) => <input {...control} />}
      </Field>,
    );

    expect(screen.getByLabelText('API key (optional)')).toBeInTheDocument();
  });
});

describe('TextField', () => {
  it('is a labelled text input that reports typing', async () => {
    const onChange = vi.fn();
    render(<TextField label="Sign-in name" placeholder="writer" onChange={onChange} />);

    const input = screen.getByRole('textbox', { name: 'Sign-in name' });
    await userEvent.type(input, 'admin');

    expect(input).toHaveValue('admin');
    expect(onChange).toHaveBeenCalledTimes(5);
  });

  it('announces its hint and uses monospace when asked', () => {
    render(<TextField label="Model identifier" hint="Typed by hand." mono />);

    const input = screen.getByRole('textbox', { name: 'Model identifier' });
    expect(input).toHaveAccessibleDescription('Typed by hand.');
    expect(input).toHaveClass('control--mono');
  });
});

describe('PasswordField', () => {
  it('hides what is typed until asked to show it', async () => {
    render(<PasswordField label="Password" />);

    const input = screen.getByLabelText('Password');
    const toggle = screen.getByRole('button', { name: 'Show password' });
    expect(input).toHaveAttribute('type', 'password');
    expect(toggle).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(toggle);

    expect(input).toHaveAttribute('type', 'text');
    expect(toggle).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('TextArea', () => {
  it('is a labelled multi-line input', async () => {
    render(<TextArea label="Note for the history" rows={3} error="Add a note." />);

    const area = screen.getByRole('textbox', { name: 'Note for the history' });
    await userEvent.type(area, 'Line one');

    expect(area.tagName).toBe('TEXTAREA');
    expect(area).toHaveValue('Line one');
    expect(area).toBeInvalid();
  });
});

describe('Select', () => {
  it('offers its options and reports the choice', async () => {
    const onChange = vi.fn();
    render(
      <Select
        label="Approximate length"
        defaultValue="short"
        onChange={(event) => onChange(event.target.value)}
        options={[
          { value: 'short', label: 'Short, about 600 words' },
          { value: 'long', label: 'Long, about 2,000 words' },
        ]}
      />,
    );

    const select = screen.getByRole('combobox', { name: 'Approximate length' });
    await userEvent.selectOptions(select, 'Long, about 2,000 words');

    expect(select).toHaveValue('long');
    expect(onChange).toHaveBeenCalledWith('long');
  });
});
