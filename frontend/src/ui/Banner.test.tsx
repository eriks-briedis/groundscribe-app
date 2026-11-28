import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Banner } from './Banner';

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

  it('offers Dismiss only when it can be dismissed', async () => {
    const onDismiss = vi.fn();
    const { rerender } = render(<Banner>Saved.</Banner>);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();

    rerender(<Banner onDismiss={onDismiss}>Saved.</Banner>);
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
