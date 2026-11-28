import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ADMIN, WRITER, address, backendFor, firstRunBackend, openApp } from '@/test/app';
import { fakeBackend, noContent, refusal } from '@/test/backend';

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const heading = (name: string) => screen.findByRole('heading', { name });

describe('before any account exists', () => {
  it.each(['/', '/projects', '/sign-in', '/settings/password', '/admin/accounts', '/setup/a-token'])(
    'sends %s to first-run setup',
    async (path) => {
      firstRunBackend();
      openApp(path);

      expect(await heading('Create the administrator account')).toBeInTheDocument();
      expect(address()).toBe('/setup');
    },
  );
});

describe('signed out', () => {
  it('sends a protected address to sign-in and remembers it', async () => {
    backendFor(null);
    openApp('/settings/sessions');

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe('/sign-in?next=%2Fsettings%2Fsessions');
  });

  it('sends the root address to plain sign-in', async () => {
    backendFor(null);
    openApp('/');

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe('/sign-in');
  });

  it('sends first-run setup to sign-in once it is closed', async () => {
    backendFor(null);
    openApp('/setup');

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe('/sign-in');
  });

  it('says nothing about whether an address exists', async () => {
    backendFor(null);
    openApp('/no/such/page');

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(screen.queryByText('Page not found')).not.toBeInTheDocument();
  });

  it('uses the two-panel frame, without app navigation, for sign-in', async () => {
    backendFor(null);
    openApp('/sign-in');

    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent(
      'Write freely. Inspect the evidence.',
    );
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  });
});

describe('signed in', () => {
  it.each(['/', '/sign-in', '/setup'])('sends %s to Projects', async (path) => {
    backendFor(WRITER);
    openApp(path);

    expect(await heading('Projects')).toBeInTheDocument();
    expect(address()).toBe('/projects');
  });

  it.each([
    ['/projects', 'Projects'],
    ['/projects/p1/sources', 'Sources'],
    ['/projects/p1/brief', 'Draft brief'],
    ['/projects/p1/editor', 'Editor'],
    ['/projects/p1/versions', 'Version history'],
    ['/projects/p1/export', 'Export'],
    ['/settings/model', 'Model connection'],
  ])('keeps %s as the %s placeholder', async (path, name) => {
    backendFor(WRITER);
    openApp(path);

    expect(await heading(name)).toBeInTheDocument();
    expect(screen.getByText('This screen is not built yet.')).toBeInTheDocument();
  });

  it('shows who is signed in, and no Accounts item, to a user', async () => {
    backendFor(WRITER);
    openApp('/projects');

    await heading('Projects');
    expect(screen.getByText('Writer')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Accounts' })).not.toBeInTheDocument();
  });

  it('shows the role and the Accounts item to an administrator', async () => {
    backendFor(ADMIN);
    openApp('/projects');

    await heading('Projects');
    expect(screen.getByText('Admin · Administrator')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Accounts' })).toHaveAttribute('href', '/admin/accounts');
  });

  it('tells a user that the accounts page does not exist', async () => {
    const backend = backendFor(WRITER);
    openApp('/admin/accounts');

    expect(await heading('Page not found')).toBeInTheDocument();
    expect(backend.requests.map((request) => request.path)).toEqual(['/auth/status']);
  });

  it('has a way back from an unknown address', async () => {
    backendFor(WRITER);
    openApp('/no/such/page');

    await userEvent.click(await screen.findByRole('link', { name: 'Go to Projects' }));

    expect(address()).toBe('/projects');
  });

  it('marks the current section in the main and settings navigation', async () => {
    backendFor(WRITER);
    openApp('/settings/password');

    await heading('Password');
    expect(screen.getAllByRole('link', { name: 'Settings' })[0]).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('navigation', { name: 'Settings' })).toBeInTheDocument();
  });

  it('shows the project navigation inside a project', async () => {
    backendFor(WRITER);
    openApp('/projects/p1/editor');

    expect(await screen.findByRole('navigation', { name: 'Project' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
  });
});

describe('signing out', () => {
  it('ends the session on the server and lands on plain sign-in', async () => {
    const backend = backendFor(WRITER, { '/auth/sign-out': () => noContent() });
    openApp('/settings/model');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }));

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe('/sign-in');
    expect(backend.commands.map((request) => request.path)).toEqual(['/auth/sign-out']);
  });

  it('says so, and stays signed in, when the server cannot be told', async () => {
    backendFor(WRITER, { '/auth/sign-out': () => refusal(503, 'busy') });
    openApp('/projects');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('You are still signed in.');
    expect(address()).toBe('/projects');
  });
});

describe('a session that ends under the person', () => {
  it('returns them to sign-in, and after signing in, to where they were', async () => {
    let live = true;
    backendFor(WRITER, {
      '/auth/sessions': () =>
        live
          ? [{ id: 's1', label: 'Firefox on Linux', created_at: '2026-03-01T10:00:00Z', last_seen_at: '2026-03-01T10:00:00Z', current: true }]
          : refusal(401, 'Sign in to continue.'),
      '/auth/sign-in': () => {
        live = true;
        return WRITER;
      },
    });
    openApp('/settings/password');
    await heading('Password');

    live = false;
    await userEvent.click(screen.getByRole('link', { name: 'Active sessions' }));

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe('/sign-in?next=%2Fsettings%2Fsessions');
    expect(screen.getByRole('status')).toHaveTextContent('Your session ended.');

    await userEvent.type(screen.getByLabelText('Sign-in name'), 'writer');
    await userEvent.type(screen.getByLabelText('Password'), 'a long passphrase{Enter}');

    expect(await heading('Active sessions')).toBeInTheDocument();
    expect(address()).toBe('/settings/sessions');
    expect(await screen.findByText('Firefox on Linux')).toBeInTheDocument();
  });
});

describe('starting', () => {
  it('says the application could not start, and tries again on request', async () => {
    let up = false;
    fakeBackend({
      '/auth/status': () =>
        up ? { setup_required: false, user: WRITER } : refusal(500, 'Internal Server Error'),
    });
    openApp('/projects');

    expect(await screen.findByRole('alert')).toHaveTextContent('GroundScribe could not start');

    up = true;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await heading('Projects')).toBeInTheDocument();
  });

  it('serves the component gallery in development even when the backend is down', async () => {
    const backend = fakeBackend({ '/auth/status': () => refusal(500, 'down') });
    openApp('/_ui');

    expect(await heading('UI gallery')).toBeInTheDocument();
    await waitFor(() => expect(backend.requests.length).toBeGreaterThan(0));
    expect(screen.queryByText('GroundScribe could not start')).not.toBeInTheDocument();
  });
});
