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

const SYSTEM = 'Follow the system theme';
const LIGHT = 'Light theme';
const DARK = 'Dark theme';

const option = (name: string) => screen.getByRole('button', { name });

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

describe('the colour theme', () => {
  it('defers to the system until somebody says otherwise', () => {
    mount();

    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
    expect(option(SYSTEM)).toHaveAttribute('aria-pressed', 'true');
  });

  it('stamps the choice on the root element, where the stylesheet can win with it', async () => {
    mount();

    await userEvent.click(option(DARK));

    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    expect(option(DARK)).toHaveAttribute('aria-pressed', 'true');
    expect(option(SYSTEM)).toHaveAttribute('aria-pressed', 'false');
  });

  it('hands the decision back to the machine when the system is chosen again', async () => {
    mount();

    await userEvent.click(option(LIGHT));
    await userEvent.click(option(SYSTEM));

    // The attribute is gone, not set to the theme that happened to be showing.
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
  });

  it('names every option, since each shows only an icon', () => {
    mount();

    for (const name of [SYSTEM, LIGHT, DARK]) expect(option(name)).toHaveAttribute('title', name);
  });

  it('remembers the choice for the next visit', async () => {
    const first = mount();
    await userEvent.click(option(DARK));
    first.unmount();

    expect(localStorage.getItem(THEME_KEY)).toBe('dark');

    mount();
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });
});
