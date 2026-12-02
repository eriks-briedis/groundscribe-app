import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ADMIN, WRITER, address, backendFor, firstRunBackend, openApp } from '@/test/app';
import { fakeBackend, noContent, refusal } from '@/test/backend';
import { NO_DRAFT } from '@/test/draft';
import { OPENED } from '@/test/editorScreen';

import { SESSION_CHANNEL } from './sessionChannel';

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const heading = (name: string) => screen.findByRole('heading', { name });

describe('before any account exists', () => {
  it.each(['/', '/projects', '/sign-in', '/settings/password', '/settings/accounts', '/setup/a-token'])(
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

  it.each(['/projects/p1/articles/a1/versions', '/projects/p1/articles/a1/export', '/projects/p1'])('sends %s to sign-in and remembers it', async (path) => {
    backendFor(null);
    openApp(path);

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe(`/sign-in?next=${encodeURIComponent(path)}`);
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

    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Sign in');
    expect(screen.getByRole('banner')).toHaveTextContent('Write freely. Inspect the evidence.');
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

  it('shows who is signed in to a user, with no Accounts item in the header or the settings menu', async () => {
    backendFor(WRITER);
    openApp('/settings/password');

    await heading('Password');
    expect(screen.getByText('Writer')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Accounts' })).not.toBeInTheDocument();
    const menu = within(screen.getByRole('navigation', { name: 'Settings' })).getAllByRole('link');
    expect(menu.map((link) => link.textContent)).toEqual(['Model connection', 'Password', 'Active sessions', 'Access keys', 'Model calls']);
    expect(menu[3]).toHaveAttribute('href', '/settings/access-keys');
    expect(menu[4]).toHaveAttribute('href', '/settings/model-calls');
  });

  it('shows the role to an administrator, and Accounts as the last item of the settings menu only', async () => {
    backendFor(ADMIN);
    openApp('/settings/password');

    await heading('Password');
    expect(screen.getByText('Admin · Administrator')).toBeInTheDocument();
    expect(within(screen.getByRole('navigation', { name: 'Main' })).queryByRole('link', { name: 'Accounts' })).not.toBeInTheDocument();
    const menu = within(screen.getByRole('navigation', { name: 'Settings' })).getAllByRole('link');
    expect(menu.map((link) => link.textContent)).toEqual(['Model connection', 'Password', 'Active sessions', 'Access keys', 'Model calls', 'Accounts']);
    expect(menu[5]).toHaveAttribute('href', '/settings/accounts');
  });

  it('marks Settings as the current place of the header on the accounts page', async () => {
    backendFor(ADMIN, { '/admin/users': [] });
    openApp('/settings/accounts');

    await heading('Accounts');
    expect(within(screen.getByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Settings' })).toHaveAttribute('aria-current', 'page');
    expect(within(screen.getByRole('navigation', { name: 'Settings' })).getByRole('link', { name: 'Accounts' })).toHaveAttribute('aria-current', 'page');
  });

  it('tells a person that the old address of the accounts page does not exist', async () => {
    backendFor(ADMIN);
    openApp('/admin/accounts');

    expect(await screen.findByRole('heading', { name: 'Page not found', level: 1 })).toBeInTheDocument();
  });

  it('tells a user that the accounts page does not exist', async () => {
    const backend = backendFor(WRITER);
    openApp('/settings/accounts');

    expect(await screen.findByRole('heading', { name: 'Page not found', level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('main')).toContainElement(screen.getByRole('heading', { level: 1 }));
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
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': OPENED, '/projects/p-1/articles/a-1/draft': NO_DRAFT, '/projects/p-1/sources': [] });
    openApp('/projects/p-1/articles/a-1/draft');

    expect(await screen.findByRole('navigation', { name: 'Project' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Articles' })).toHaveAttribute('href', '/projects/p-1');
    expect(screen.getByRole('link', { name: 'Sources' })).toHaveAttribute('href', '/projects/p-1/sources');
    expect(screen.getByRole('link', { name: 'Editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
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
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('GroundScribe could not start');
    expect(screen.getByRole('main')).toBeInTheDocument();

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

describe('an address or an answer the application did not expect', () => {
  it('ignores a return address that leads to another site, instead of failing on it', async () => {
    backendFor(WRITER);
    openApp('/sign-in?next=%2F%09%2Fevil.example');

    expect(await heading('Projects')).toBeInTheDocument();
    expect(address()).toBe('/projects');
  });

  it('shows a message with a way on when a screen fails to render, not a blank page', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    let broken = true;
    // Not a list: the accounts table cannot render it.
    backendFor(ADMIN, { '/admin/users': () => (broken ? { unexpected: true } : []) });
    openApp('/settings/accounts');

    const problem = await screen.findByRole('alert');
    expect(problem).toHaveTextContent('This page could not be shown');
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('This page could not be shown');
    expect(screen.getByRole('main')).toContainElement(problem);
    expect(document.title).toBe('Something went wrong · GroundScribe');
    expect(screen.getByRole('button', { name: 'Reload the page' })).toBeInTheDocument();

    broken = false;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await heading('Accounts')).toBeInTheDocument();
  });
});

describe('moving between screens', () => {
  it.each([
    [WRITER, '/projects', 'Projects · GroundScribe'],
    [WRITER, '/projects/p1/articles/a1/editor', 'Editor · GroundScribe'],
    [WRITER, '/settings/sessions', 'Active sessions · GroundScribe'],
    [WRITER, '/settings/access-keys', 'Access keys · GroundScribe'],
    [ADMIN, '/settings/accounts', 'Accounts · GroundScribe'],
    [null, '/projects', 'Sign in · GroundScribe'],
    [WRITER, '/nowhere', 'Page not found · GroundScribe'],
    // A person who may not open the page is told it does not exist, in the title too.
    [WRITER, '/settings/accounts', 'Page not found · GroundScribe'],
  ])('names the screen in the document title (%o at %s)', async (user, path, title) => {
    backendFor(user, { '/auth/sessions': [], '/admin/users': [], '/settings/access-keys': { keys: [] } });
    openApp(path);

    await waitFor(() => expect(document.title).toBe(title));
  });

  it('moves focus to the heading of the new screen, or to its main region when it has none', async () => {
    backendFor(WRITER, { '/auth/sessions': [] });
    openApp('/projects');
    await heading('Projects');
    // Nothing is taken from the person on the first screen they open.
    expect(document.body).toHaveFocus();

    await userEvent.click(screen.getByRole('link', { name: 'Settings' }));
    expect(await heading('Model connection')).toHaveFocus();

    await userEvent.click(screen.getByRole('link', { name: 'Active sessions' }));
    expect(await heading('Active sessions')).toHaveFocus();
    expect(document.title).toBe('Active sessions · GroundScribe');
  });

  it('leaves focus in a field the new screen put it in', async () => {
    backendFor(WRITER, { '/auth/sign-out': () => noContent() });
    openApp('/projects');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }));

    expect(await screen.findByLabelText('Sign-in name')).toHaveFocus();
  });

  it('starts with a link that skips the navigation and puts focus in the main region', async () => {
    backendFor(WRITER);
    openApp('/projects');
    await heading('Projects');

    await userEvent.tab();
    const skip = screen.getByRole('link', { name: 'Skip to content' });
    expect(skip).toHaveFocus();

    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('main')).toHaveFocus();
    expect(address()).toBe('/projects');
  });
});

describe('several tabs of one browser', () => {
  /** Another tab of this browser, as far as the channel can tell. */
  function otherTab() {
    const channel = new BroadcastChannel(SESSION_CHANNEL);
    const heard: unknown[] = [];
    channel.addEventListener('message', (event) => heard.push((event as MessageEvent).data));
    return { channel, heard };
  }

  it('drops protected content and goes to sign-in when another tab signs out', async () => {
    backendFor(WRITER, { '/auth/sessions': [] });
    openApp('/settings/sessions');
    await heading('Active sessions');
    const other = otherTab();

    other.channel.postMessage('signed-out');

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Active sessions' })).not.toBeInTheDocument();
    expect(address()).toBe('/sign-in');
    other.channel.close();
  });

  it('tells the other tabs when this one signs out, and not when signing out failed', async () => {
    let refuse = true;
    backendFor(WRITER, { '/auth/sign-out': () => (refuse ? refusal(503, 'busy') : noContent()) });
    openApp('/projects');
    const other = otherTab();

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }));
    await screen.findByRole('alert');
    refuse = false;
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));

    await waitFor(() => expect(other.heard).toEqual(['signed-out']));
    other.channel.close();
  });

  it('tells the other tabs when this one signs in', async () => {
    backendFor(null, { '/auth/sign-in': () => WRITER });
    openApp('/sign-in');
    const other = otherTab();

    await userEvent.type(await screen.findByLabelText('Sign-in name'), 'writer');
    await userEvent.type(screen.getByLabelText('Password'), 'a long passphrase{Enter}');

    await waitFor(() => expect(other.heard).toEqual(['signed-in']));
    other.channel.close();
  });

  it('asks the server who is signed in when another tab signs in', async () => {
    let user: typeof WRITER | null = null;
    fakeBackend({ '/auth/status': () => ({ setup_required: false, user }) });
    openApp('/sign-in');
    await heading('Sign in');
    const other = otherTab();

    user = WRITER;
    other.channel.postMessage('signed-in');

    expect(await heading('Projects')).toBeInTheDocument();
    other.channel.close();
  });

  it('keeps the screen when that question cannot be answered', async () => {
    let up = true;
    fakeBackend({ '/auth/status': () => (up ? { setup_required: false, user: WRITER } : refusal(500, 'down')) });
    const view = openApp('/projects');
    await heading('Projects');
    const other = otherTab();

    up = false;
    const asked = vi.mocked(globalThis.fetch).mock.calls.length;
    other.channel.postMessage('signed-in');

    await waitFor(() => expect(vi.mocked(globalThis.fetch).mock.calls.length).toBeGreaterThan(asked));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(view.container).not.toHaveTextContent('could not start');
    other.channel.close();
  });

  it('uses storage events where there is no BroadcastChannel', async () => {
    vi.stubGlobal('BroadcastChannel', undefined);
    backendFor(WRITER, { '/auth/sign-out': () => noContent(), '/auth/sessions': [] });
    openApp('/settings/sessions');
    await heading('Active sessions');

    // What the browser sends this tab when another one writes the key.
    window.dispatchEvent(new StorageEvent('storage', { key: SESSION_CHANNEL, newValue: 'signed-out 1' }));

    expect(await heading('Sign in')).toBeInTheDocument();
    expect(address()).toBe('/sign-in');
  });

  it('writes the storage key on sign-out where there is no BroadcastChannel', async () => {
    vi.stubGlobal('BroadcastChannel', undefined);
    backendFor(WRITER, { '/auth/sign-out': () => noContent() });
    openApp('/projects');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }));

    await heading('Sign in');
    expect(localStorage.getItem(SESSION_CHANNEL)).toMatch(/^signed-out \d+$/);
  });
});
