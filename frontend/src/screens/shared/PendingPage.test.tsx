import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { WRITER, backendFor } from '@/test/app';

import { PendingPage } from './PendingPage';

function renderPage(error: string | null, onRetry = vi.fn()) {
  backendFor(WRITER);
  render(<PendingPage opening="Opening the article" failure="This article could not be opened." error={error} onRetry={onRetry} />);
  return onRetry;
}

describe('PendingPage', () => {
  it('says what is being opened while it waits', () => {
    renderPage(null);

    expect(screen.getByRole('status')).toHaveTextContent('Opening the article');
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('gives the reason and offers to try again when it failed', async () => {
    const retry = renderPage('Internal Server Error');

    expect(screen.getByRole('alert')).toHaveTextContent('This article could not be opened. Internal Server Error');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(retry).toHaveBeenCalledTimes(1);
  });
});
