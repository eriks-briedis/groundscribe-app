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

const TO_DARK = 'Switch to the dark theme';
const TO_LIGHT = 'Switch to the light theme';

const toggle = (name: string) => screen.getByRole('button', { name });

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

afterEach(() => vi.unstubAllGlobals());

describe('the colour theme', () => {
  it('defers to the system until the button is pressed', () => {
    mount();

    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
    expect(toggle(TO_DARK)).toBeInTheDocument();
  });

  it('offers light first when the system is dark', async () => {
    systemPrefersDark(true);
    mount();

    await userEvent.click(toggle(TO_LIGHT));

    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
  });

  it('stamps the choice on the root element, where the stylesheet can win with it', async () => {
    mount();

    await userEvent.click(toggle(TO_DARK));

    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });

  it('goes back and forth between light and dark from then on', async () => {
    mount();

    await userEvent.click(toggle(TO_DARK));
    await userEvent.click(toggle(TO_LIGHT));
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');

    await userEvent.click(toggle(TO_DARK));
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });

  it('remembers the choice for the next visit', async () => {
    const first = mount();
    await userEvent.click(toggle(TO_DARK));
    first.unmount();

    expect(localStorage.getItem(THEME_KEY)).toBe('dark');

    mount();
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });
});
