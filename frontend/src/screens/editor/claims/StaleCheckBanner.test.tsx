import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { StaleCheckBanner } from './StaleCheckBanner';

describe('the banner after a check that left results out', () => {
  it('says how many were left out, without blaming the writer\'s edit alone', () => {
    render(<StaleCheckBanner notice={{ discarded: 3 }} onDismiss={vi.fn()} />);

    expect(screen.getByRole('status')).toHaveTextContent(
      'Some results of the last check were not used because the article or its sources changed while it ran (3 discarded). Checking again after you pause.',
    );
    expect(screen.queryByText(/after your edit/)).not.toBeInTheDocument();
  });

  it('can be dismissed', async () => {
    const onDismiss = vi.fn();
    render(<StaleCheckBanner notice={{ discarded: 1 }} onDismiss={onDismiss} />);

    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
