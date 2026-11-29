import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { StaleCheckBanner } from './StaleCheckBanner';

describe('the banner after a check that overlapped edits', () => {
  it('names the revision and says how many results were left out', () => {
    render(<StaleCheckBanner notice={{ revision: 14, discarded: 3 }} onDismiss={vi.fn()} />);

    const banner = screen.getByRole('status');
    expect(banner).toHaveTextContent('A check started on revision 14 finished after your edit.');
    expect(banner).toHaveTextContent('Its results were kept only for sentences you did not change. 3 results were discarded.');
  });

  it('says "1 result was discarded" for one', () => {
    render(<StaleCheckBanner notice={{ revision: 14, discarded: 1 }} onDismiss={vi.fn()} />);

    expect(screen.getByRole('status')).toHaveTextContent('1 result was discarded.');
  });

  it('can be dismissed', async () => {
    const onDismiss = vi.fn();
    render(<StaleCheckBanner notice={{ revision: 14, discarded: 1 }} onDismiss={onDismiss} />);

    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
