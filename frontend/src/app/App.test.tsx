import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import { App } from './App';

function open(path: string) {
  window.history.replaceState(null, '', path);
  return render(<App />);
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

describe('the application', () => {
  it('sends the root address to Projects', async () => {
    open('/');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/projects');
  });

  it.each([
    ['/setup', 'First-run setup'],
    ['/setup/one-time-token', 'Account setup'],
    ['/sign-in', 'Sign in'],
    ['/projects', 'Projects'],
    ['/projects/p1/sources', 'Sources'],
    ['/projects/p1/brief', 'Draft brief'],
    ['/projects/p1/editor', 'Editor'],
    ['/projects/p1/versions', 'Version history'],
    ['/projects/p1/export', 'Export'],
    ['/settings/model', 'Model connection'],
    ['/settings/password', 'Password'],
    ['/settings/sessions', 'Active sessions'],
    ['/admin/accounts', 'Accounts'],
  ])('registers %s as the %s screen', (path, name) => {
    open(path);

    expect(screen.getByRole('heading', { name })).toBeInTheDocument();
  });

  it('shows the main navigation outside a project and marks the current section', () => {
    open('/settings/password');

    const main = screen.getByRole('navigation', { name: 'Main' });
    expect(main).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Settings' })[0]).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(screen.getByRole('navigation', { name: 'Settings' })).toBeInTheDocument();
  });

  it('shows the project navigation inside a project', () => {
    open('/projects/p1/editor');

    expect(screen.getByRole('navigation', { name: 'Project' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Sources' })).toHaveAttribute(
      'href',
      '/projects/p1/sources',
    );
  });

  it('uses the two-panel frame, without app navigation, for sign-in', () => {
    open('/sign-in');

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Write freely. Inspect the evidence.',
    );
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  });

  it('has a way back from an unknown address', async () => {
    open('/no/such/page');

    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('link', { name: 'Go to Projects' }));

    expect(window.location.pathname).toBe('/projects');
  });

  it('serves the component gallery in development', async () => {
    open('/_ui');

    expect(await screen.findByRole('heading', { name: 'UI gallery' })).toBeInTheDocument();
  });
});
