import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Button } from './Button';
import { EmptyState } from './EmptyState';
import { ICON_NAMES, Icon, LogoMark } from './Icon';
import { Spinner } from './Spinner';
import { Table } from './Table';

describe('Icon', () => {
  it('is hidden from assistive technology unless it is given a label', () => {
    const { container } = render(<Icon name="undo" />);

    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('is a named image when labelled', () => {
    render(<Icon name="link" label="Evidence-linked" />);

    expect(screen.getByRole('img', { name: 'Evidence-linked' })).toBeInTheDocument();
  });

  it.each(ICON_NAMES)('draws %s with the text colour', (name) => {
    const { container } = render(<Icon name={name} size={20} />);
    const svg = container.querySelector('svg');

    expect(svg).toHaveAttribute('width', '20');
    expect(svg?.childElementCount).toBeGreaterThan(0);
    expect(`${svg?.getAttribute('stroke')} ${svg?.getAttribute('fill')}`).toContain('currentColor');
  });

  it('draws the logo mark as decoration', () => {
    const { container } = render(<LogoMark inverse />);

    expect(container.querySelector('svg')).toHaveClass('logo-mark--inverse');
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });
});

describe('Table', () => {
  it('is a named table that keeps ordinary row and cell markup', () => {
    render(
      <Table caption="Accounts">
        <thead>
          <tr>
            <th>Person</th>
            <th>Role</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Admin</td>
            <td>Administrator</td>
          </tr>
        </tbody>
      </Table>,
    );

    const table = screen.getByRole('table', { name: 'Accounts' });
    expect(within(table).getAllByRole('columnheader')).toHaveLength(2);
    expect(within(table).getByRole('cell', { name: 'Admin' })).toBeInTheDocument();
  });
});

describe('Spinner', () => {
  it('announces what is in progress', () => {
    render(<Spinner label="Extracting text" />);

    expect(screen.getByRole('status')).toHaveTextContent('Extracting text');
  });
});

describe('EmptyState', () => {
  it('says what is missing and offers the next step', () => {
    render(
      <EmptyState
        title="No sources yet"
        description="Upload a file or paste text."
        action={<Button variant="primary">Add a source</Button>}
      />,
    );

    expect(screen.getByRole('heading', { name: 'No sources yet' })).toBeInTheDocument();
    expect(screen.getByText('Upload a file or paste text.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add a source' })).toBeInTheDocument();
  });
});
