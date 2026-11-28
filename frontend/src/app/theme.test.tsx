import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import { THEME_KEY, ThemeProvider, ThemeToggle } from './theme';

function mount() {
  return render(
    <ThemeProvider>
      <ThemeToggle />
    </ThemeProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

describe('the colour theme', () => {
  it('defers to the system until somebody says otherwise', () => {
    mount();

    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
    expect(screen.getByRole('button', { name: 'Auto' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('stamps the choice on the root element, where the stylesheet can win with it', async () => {
    mount();

    await userEvent.click(screen.getByRole('button', { name: 'Dark' }));

    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    expect(screen.getByRole('button', { name: 'Dark' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('hands the decision back to the machine when Auto is chosen again', async () => {
    mount();

    await userEvent.click(screen.getByRole('button', { name: 'Light' }));
    await userEvent.click(screen.getByRole('button', { name: 'Auto' }));

    // The attribute is gone, not set to the theme that happened to be showing.
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
  });

  it('remembers the choice for the next visit', async () => {
    const first = mount();
    await userEvent.click(screen.getByRole('button', { name: 'Dark' }));
    first.unmount();

    expect(localStorage.getItem(THEME_KEY)).toBe('dark');

    mount();
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });
});
