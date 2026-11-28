import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { DiffViewer } from './DiffViewer';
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

describe('DiffViewer', () => {
  it('shows the counts and marks each line in words as well as colour', () => {
    render(
      <DiffViewer
        diff={{
          added: 1,
          removed: 1,
          lines: [
            { kind: 'context', text: 'We moved the suite.' },
            { kind: 'removed', text: '9 of 10 tests passed.' },
            { kind: 'added', text: '6 of 10 tests passed.' },
          ],
        }}
      />,
    );

    expect(screen.getByTestId('diff-summary')).toHaveTextContent('+1 −1 lines');
    const lines = screen.getAllByRole('listitem');
    expect(lines.map((line) => line.dataset.kind)).toEqual(['context', 'removed', 'added']);
    expect(lines[1]).toHaveTextContent('Removed: 9 of 10 tests passed.');
    expect(lines[2]).toHaveTextContent('Added: 6 of 10 tests passed.');
  });

  it('says so when there is nothing to compare', () => {
    render(<DiffViewer diff={null} />);

    expect(screen.getByText('No earlier version to compare against.')).toBeInTheDocument();
  });
});
