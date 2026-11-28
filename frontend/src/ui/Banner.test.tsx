import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Banner } from './Banner';
import { Button } from './Button';

describe('Banner', () => {
  it('is a polite status by default', () => {
    render(<Banner title="A check finished after your edit.">One result was discarded.</Banner>);

    const banner = screen.getByRole('status');
    expect(banner).toHaveTextContent('A check finished after your edit. One result was discarded.');
    expect(banner).toHaveClass('banner--info');
  });

  it('announces an error at once', () => {
    render(<Banner tone="error">The endpoint refused the key.</Banner>);

    expect(screen.getByRole('alert')).toHaveClass('banner--error');
  });

  it.each([
    ['info', 'info'],
    ['warning', 'warning'],
    ['error', 'not-readable'],
  ] as const)('gives the %s tone its own icon', (tone, icon) => {
    const { container } = render(<Banner tone={tone}>Message</Banner>);

    expect(container.querySelector('svg')).toHaveAttribute('data-icon', icon);
  });

  it('shows its actions after the message, as buttons that work', async () => {
    const onReload = vi.fn();
    render(
      <Banner tone="warning" actions={<Button onClick={onReload}>Reload</Button>}>
        The list changed.
      </Banner>,
    );

    const banner = screen.getByRole('status');
    const reload = within(banner).getByRole('button', { name: 'Reload' });
    expect(banner.querySelector('.banner__message')?.nextElementSibling).toContainElement(reload);
    await userEvent.click(reload);

    expect(onReload).toHaveBeenCalledTimes(1);
    expect(within(banner).getByText('The list changed.')).not.toContainElement(reload);
  });

  it('shows no row of actions when it has none', () => {
    const { container } = render(<Banner>Saved.</Banner>);

    expect(container.querySelector('.banner__actions')).toBeNull();
  });

  it('offers Dismiss only when it can be dismissed', async () => {
    const onDismiss = vi.fn();
    const { rerender } = render(<Banner>Saved.</Banner>);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();

    rerender(<Banner onDismiss={onDismiss}>Saved.</Banner>);
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
