import { render, screen } from '@testing-library/react';
import { createRef } from 'react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Button } from './Button';
import { IconButton } from './IconButton';

describe('Button', () => {
  it('is a button that does not submit a form unless asked to', async () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Check now</Button>);

    const button = screen.getByRole('button', { name: 'Check now' });
    await userEvent.click(button);

    expect(button).toHaveAttribute('type', 'button');
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('ignores clicks but keeps the focus while it is only waiting (aria-disabled)', async () => {
    const onClick = vi.fn();
    const onSubmit = vi.fn((event: { preventDefault: () => void }) => event.preventDefault());
    render(
      <form onSubmit={onSubmit}>
        <Button type="submit" aria-disabled onClick={onClick}>
          Saving…
        </Button>
      </form>,
    );

    const button = screen.getByRole('button', { name: 'Saving…' });
    await userEvent.click(button);

    expect(onClick).not.toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
    expect(button).toHaveFocus();
    expect(button).not.toBeDisabled();
  });

  it('carries its variant and size as classes', () => {
    render(
      <Button variant="primary" size="xl" block>
        Sign in
      </Button>,
    );

    expect(screen.getByRole('button', { name: 'Sign in' })).toHaveClass(
      'button',
      'button--primary',
      'button--xl',
      'button--block',
    );
  });

  it.each(['primary', 'outline', 'secondary', 'quiet', 'danger'] as const)(
    'renders the %s variant',
    (variant) => {
      render(<Button variant={variant}>Go</Button>);
      expect(screen.getByRole('button', { name: 'Go' })).toHaveClass(`button--${variant}`);
    },
  );

  it('renders as a link when given an href', () => {
    render(
      <Button href="/projects" variant="outline">
        Open
      </Button>,
    );

    const link = screen.getByRole('link', { name: 'Open' });
    expect(link).toHaveAttribute('href', '/projects');
    expect(link).toHaveClass('button--outline');
  });

  it('hands its element to a ref, so that focus can be returned to it', () => {
    const ref = createRef<HTMLButtonElement>();
    render(<Button ref={ref}>Rename</Button>);

    expect(ref.current).toBe(screen.getByRole('button', { name: 'Rename' }));
  });

  it('hands its element to a ref when it is a link', () => {
    const ref = createRef<HTMLAnchorElement>();
    render(
      <Button ref={ref} href="/projects">
        Open
      </Button>,
    );

    expect(ref.current).toBe(screen.getByRole('link', { name: 'Open' }));
  });

  it('does not fire when disabled', async () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Save
      </Button>,
    );

    await userEvent.click(screen.getByRole('button', { name: 'Save' }));

    expect(onClick).not.toHaveBeenCalled();
  });
});

describe('IconButton', () => {
  it('hands its element to a ref', () => {
    const ref = createRef<HTMLButtonElement>();
    render(<IconButton ref={ref} icon="undo" label="Undo" />);

    expect(ref.current).toBe(screen.getByRole('button', { name: 'Undo' }));
  });

  it('is named by its label, not by its icon', async () => {
    const onClick = vi.fn();
    render(<IconButton icon="undo" label="Undo" onClick={onClick} />);

    const button = screen.getByRole('button', { name: 'Undo' });
    await userEvent.click(button);

    expect(button.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
