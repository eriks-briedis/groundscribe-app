import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { THEME_KEY, ThemeProvider, ThemeToggle } from './theme';

function mount() {
  return render(
    <ThemeProvider>
      <ThemeToggle />
    </ThemeProvider>,
  );
}

function systemPrefersDark(matches: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({ matches, addEventListener: () => undefined, removeEventListener: () => undefined })),
  );
}

const toggle = () => screen.getByRole('switch', { name: 'Dark theme' });

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

afterEach(() => vi.unstubAllGlobals());

describe('the colour theme', () => {
  it('defers to the system until somebody says otherwise', () => {
    mount();

    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
    expect(toggle()).toHaveAttribute('aria-checked', 'false');
  });

  it('shows the system\'s dark theme as on', () => {
    systemPrefersDark(true);
    mount();

    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
    expect(toggle()).toHaveAttribute('aria-checked', 'true');
  });

  it('stamps the choice on the root element, where the stylesheet can win with it', async () => {
    mount();

    await userEvent.click(toggle());

    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    expect(toggle()).toHaveAttribute('aria-checked', 'true');
  });

  it('switches back to light on the next click', async () => {
    mount();

    await userEvent.click(toggle());
    await userEvent.click(toggle());

    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    expect(toggle()).toHaveAttribute('aria-checked', 'false');
  });

  it('chooses light over a system that prefers dark', async () => {
    systemPrefersDark(true);
    mount();

    await userEvent.click(toggle());

    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
  });

  it('remembers the choice for the next visit', async () => {
    const first = mount();
    await userEvent.click(toggle());
    first.unmount();

    expect(localStorage.getItem(THEME_KEY)).toBe('dark');

    mount();
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });
});
