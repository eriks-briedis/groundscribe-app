import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { Disclosure } from './Disclosure';
import { Section } from './Section';

describe('Disclosure', () => {
  it('renders its body only once opened', async () => {
    render(<Disclosure summary="History">Checked: supported</Disclosure>);
    const summary = screen.getByRole('button', { name: /History/ });

    expect(summary).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('Checked: supported')).not.toBeInTheDocument();

    await userEvent.click(summary);

    expect(summary).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Checked: supported')).toBeInTheDocument();
  });
});

describe('Section', () => {
  it('keeps closed content in the document', () => {
    render(
      <Section title="Sources" note="5">
        eval-run-notes.md
      </Section>,
    );

    expect(screen.getByRole('heading', { name: 'Sources' })).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
    expect(screen.getByText('eval-run-notes.md')).toBeInTheDocument();
    expect(screen.getByRole('group')).not.toHaveAttribute('open');
  });
});
