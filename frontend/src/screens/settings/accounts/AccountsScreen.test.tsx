import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Account } from '@/api/admin';
import { ADMIN, backendFor, openApp } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';

afterEach(() => vi.unstubAllGlobals());

const account = (id: string, display_name: string, login: string, status: Account['status']): Account => ({
  id,
  display_name,
  login,
  role: 'user',
  status,
  created_at: '2026-03-01T10:00:00Z',
});

const OWN: Account = { ...account(ADMIN.id, 'Admin', 'admin', 'active'), role: 'administrator' };
const ACTIVE = account('u-2', 'Writer Two', 'writer2', 'active');
const PENDING = account('u-1', 'Writer', 'writer', 'pending');
const DISABLED = account('u-3', 'Writer Three', 'writer3', 'disabled');

const inThreeDays = () => new Date(Date.now() + 72 * 3600_000).toISOString();
const issued = (user: Account, setup_token: string) => ({ user, setup_token, expires_at: inThreeDays() });

type Routes = Parameters<typeof backendFor>[1];

/** A backend with the four kinds of row, whose list reflects what the commands did. */
function accountsBackend(extra: Routes = {}) {
  let list = [OWN, ACTIVE, PENDING, DISABLED];
  const set = (id: string, status: Account['status']) => {
    list = list.map((item) => (item.id === id ? { ...item, status } : item));
    return list.find((item) => item.id === id);
  };
  return backendFor(ADMIN, {
    '/admin/users': (request: RecordedRequest) => {
      if (request.method === 'GET') return list;
      const body = request.body as { display_name: string; login: string; role: Account['role'] };
      const created = { ...account('u-new', body.display_name, body.login, 'pending'), role: body.role };
      list = [...list, created];
      return new Response(JSON.stringify(issued(created, 'new-token')), { status: 201 });
    },
    '/admin/users/u-2/reset': () => issued(ACTIVE, 'reset-token'),
    '/admin/users/u-1/reset': () => issued(PENDING, 'second-token'),
    '/admin/users/u-2/disable': () => set('u-2', 'disabled'),
    '/admin/users/u-3/enable': () => set('u-3', 'active'),
    ...extra,
  });
}

const row = (name: RegExp) => screen.findByRole('row', { name });
const linkAddress = (token: string) => `${window.location.origin}/setup/${token}`;

describe('the accounts screen', () => {
  it('lists each person with sign-in name, role, status in words, and the actions their status allows', async () => {
    accountsBackend();
    openApp('/settings/accounts');

    const own = await row(/Admin \(you\)/);
    expect(own).toHaveTextContent('Administrator');
    expect(within(own).queryByRole('button')).not.toBeInTheDocument();
    expect(within(own).getByRole('link', { name: 'Password' })).toHaveAttribute('href', '/settings/password');

    const active = await row(/Writer Two/);
    expect(active).toHaveTextContent('writer2');
    expect(active).toHaveTextContent('Active');
    expect(within(active).getByRole('button', { name: 'Reset password of Writer Two' })).toBeInTheDocument();
    expect(within(active).getByRole('button', { name: 'Disable Writer Two' })).toBeInTheDocument();

    const pending = await row(/Created, setup link not used/);
    expect(within(pending).getByRole('button', { name: 'New setup link for Writer' })).toBeInTheDocument();

    const disabled = await row(/Writer Three/);
    expect(disabled).toHaveTextContent('Disabled. Sessions revoked, work kept.');
    expect(within(disabled).getAllByRole('button').map((button) => button.textContent)).toEqual(['Enable']);
  });

  it('creates a user by default and shows the one-time link, with focus on Copy link', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText('Display name'), 'Writer Four');
    await user.type(screen.getByLabelText('Sign-in name'), 'writer4{Enter}');

    const panel = await screen.findByRole('region', { name: 'One-time setup link for Writer Four' });
    expect(panel).toHaveTextContent(linkAddress('new-token'));
    expect(panel).toHaveTextContent('Single use, expires in 3 days.');
    expect(panel).toHaveTextContent('this server sends no email');
    expect(panel).toHaveTextContent('shown only this once');
    expect(within(panel).getByRole('button', { name: 'Copy link' })).toHaveFocus();
    expect(backend.commands[0]?.body).toEqual({
      display_name: 'Writer Four',
      login: 'writer4',
      role: 'user',
    });
    expect(screen.getByLabelText('Display name')).toHaveValue('');
    expect(await row(/Writer Four/)).toHaveTextContent('Created, setup link not used');
  });

  it('copies the link and confirms it', async () => {
    accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText('Display name'), 'Writer Four');
    await user.type(screen.getByLabelText('Sign-in name'), 'writer4{Enter}');
    await user.click(await screen.findByRole('button', { name: 'Copy link' }));

    expect(await screen.findByText('Copied.')).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe(linkAddress('new-token'));
  });

  it('creates an administrator when that role is chosen', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText('Display name'), 'Admin Two');
    await user.type(screen.getByLabelText('Sign-in name'), 'admin2');
    await user.click(screen.getByRole('radio', { name: 'Administrator' }));
    await user.click(screen.getByRole('button', { name: 'Create account' }));

    await screen.findByRole('region', { name: /One-time setup link/ });
    expect(backend.commands[0]?.body).toMatchObject({ role: 'administrator' });
  });

  it('puts a taken sign-in name beside that field and keeps what was typed', async () => {
    accountsBackend({
      '/admin/users': (request: RecordedRequest) =>
        request.method === 'GET' ? [OWN] : refusal(409, 'That sign-in name is already in use.'),
    });
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText('Display name'), 'Writer');
    await user.type(screen.getByLabelText('Sign-in name'), 'writer{Enter}');

    const login = await screen.findByLabelText('Sign-in name');
    expect(login).toHaveAccessibleDescription('That sign-in name is already in use.');
    expect(login).toHaveFocus();
    expect(screen.getByLabelText('Display name')).toHaveValue('Writer');
  });

  it('checks the name rules before asking the server', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');

    await userEvent.click(await screen.findByRole('button', { name: 'Create account' }));

    expect(screen.getByLabelText('Display name')).toHaveAccessibleDescription('Enter a name.');
    expect(screen.getByLabelText('Sign-in name')).toHaveAccessibleDescription('Enter a sign-in name.');
    expect(backend.commands).toHaveLength(0);
  });

  it('asks before disabling, stating the consequence, and does nothing on Cancel', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.click(within(await row(/Writer Two/)).getByRole('button', { name: 'Disable Writer Two' }));

    const dialog = screen.getByRole('dialog', { name: 'Disable Writer Two?' });
    expect(dialog).toHaveTextContent('ends their sessions at once');
    expect(dialog).toHaveTextContent('deletes nothing');
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('disables the account once confirmed', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.click(within(await row(/Writer Two/)).getByRole('button', { name: 'Disable Writer Two' }));
    await user.click(screen.getByRole('button', { name: 'Disable account' }));

    expect(await row(/Writer Two.*Disabled/)).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands[0]?.path).toBe('/admin/users/u-2/disable');
  });

  it('keeps the dialog open with the reason when disabling is refused', async () => {
    accountsBackend({
      '/admin/users/u-2/disable': () => refusal(409, 'The last active administrator cannot be disabled.'),
    });
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.click(within(await row(/Writer Two/)).getByRole('button', { name: 'Disable Writer Two' }));
    await user.click(screen.getByRole('button', { name: 'Disable account' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent(
      'The last active administrator cannot be disabled.',
    );
  });

  it('asks before resetting an active account, then shows a reset link with focus on Copy link', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.click(within(await row(/Writer Two/)).getByRole('button', { name: 'Reset password of Writer Two' }));
    const dialog = screen.getByRole('dialog', { name: 'Reset the password of Writer Two?' });
    expect(dialog).toHaveTextContent('ends their sessions at once and deletes nothing');
    expect(backend.commands).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Reset password' }));

    const panel = await screen.findByRole('region', { name: 'One-time reset link for Writer Two' });
    expect(panel).toHaveTextContent(linkAddress('reset-token'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(within(panel).getByRole('button', { name: 'Copy link' })).toHaveFocus();
  });

  it('issues a pending account a new setup link without asking', async () => {
    accountsBackend();
    openApp('/settings/accounts');

    await userEvent.click(
      within(await row(/Created, setup link not used/)).getByRole('button', { name: 'New setup link for Writer' }),
    );

    const panel = await screen.findByRole('region', { name: 'One-time setup link for Writer' });
    expect(panel).toHaveTextContent(linkAddress('second-token'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('enables a disabled account in one step', async () => {
    const backend = accountsBackend();
    openApp('/settings/accounts');

    await userEvent.click(within(await row(/Writer Three/)).getByRole('button', { name: 'Enable Writer Three' }));

    expect(await row(/Writer Three.*Active/)).toBeInTheDocument();
    expect(backend.commands[0]?.path).toBe('/admin/users/u-3/enable');
  });

  it('says why an action without a dialog was refused', async () => {
    accountsBackend({ '/admin/users/u-3/enable': () => refusal(404, 'No such account.') });
    openApp('/settings/accounts');

    await userEvent.click(within(await row(/Writer Three/)).getByRole('button', { name: 'Enable Writer Three' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('No such account.');
  });

  it('names the account in each row action, so the buttons can be told apart out of the table', async () => {
    accountsBackend();
    openApp('/settings/accounts');

    await row(/Writer Two/);
    expect(screen.getByRole('button', { name: 'Reset password of Writer Two' })).toHaveTextContent(/^Reset password$/);
    expect(screen.getByRole('button', { name: 'Disable Writer Two' })).toHaveTextContent(/^Disable$/);
    expect(screen.getByRole('button', { name: 'New setup link for Writer' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Enable Writer Three' })).toBeInTheDocument();
  });

  it('announces the consequence with the confirmation dialog', async () => {
    accountsBackend();
    openApp('/settings/accounts');

    await userEvent.click(await screen.findByRole('button', { name: 'Disable Writer Two' }));

    expect(screen.getByRole('dialog', { name: 'Disable Writer Two?' })).toHaveAccessibleDescription(
      /ends their sessions at once and stops them signing in\. It deletes nothing/,
    );
  });

  it('puts focus on the row\'s action after a confirmed action replaced the button that started it', async () => {
    accountsBackend();
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Disable Writer Two' }));
    await user.click(screen.getByRole('button', { name: 'Disable account' }));

    expect(await screen.findByRole('button', { name: 'Enable Writer Two' })).toHaveFocus();
  });

  it('puts focus on the row\'s action after an action without a dialog', async () => {
    accountsBackend();
    openApp('/settings/accounts');

    await userEvent.click(await screen.findByRole('button', { name: 'Enable Writer Three' }));

    expect(await screen.findByRole('button', { name: 'Reset password of Writer Three' })).toHaveFocus();
  });

  it('keeps focus on the button, without sending twice, while its request is in flight and after a refusal', async () => {
    let answer: (response: Response) => void = () => undefined;
    const backend = accountsBackend({
      '/admin/users/u-3/enable': () => new Promise<Response>((resolve) => (answer = resolve)),
    });
    openApp('/settings/accounts');
    const user = userEvent.setup();

    const enable = await screen.findByRole('button', { name: 'Enable Writer Three' });
    await user.click(enable);
    expect(enable).toHaveAttribute('aria-disabled', 'true');
    expect(enable).not.toBeDisabled();
    expect(enable).toHaveFocus();
    await user.click(enable);
    expect(backend.commands).toHaveLength(1);

    answer(refusal(404, 'No such account.'));
    expect(await screen.findByRole('alert')).toHaveTextContent('No such account.');
    expect(screen.getByRole('button', { name: 'Enable Writer Three' })).toHaveFocus();
  });

  it('keeps Escape and the Tab order of the dialog working while the confirmed action is being sent', async () => {
    const backend = accountsBackend({ '/admin/users/u-2/disable': () => new Promise<Response>(() => undefined) });
    openApp('/settings/accounts');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Disable Writer Two' }));
    const confirm = screen.getByRole('button', { name: 'Disable account' });
    await user.click(confirm);
    await user.click(confirm);
    expect(backend.commands).toHaveLength(1);

    // Still the last stop of the dialog: Tab wraps to Cancel instead of leaving it.
    expect(confirm).toHaveFocus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('says so when the administrator’s is the only account', async () => {
    backendFor(ADMIN, { '/admin/users': [OWN] });
    openApp('/settings/accounts');

    expect(await screen.findByText(/Yours is the only account\./)).toBeInTheDocument();
  });

  it('says the list could not be loaded and offers to try again', async () => {
    let up = false;
    backendFor(ADMIN, { '/admin/users': () => (up ? [OWN] : refusal(500, 'Internal Server Error')) });
    openApp('/settings/accounts');

    const again = await screen.findByRole('button', { name: 'Try again' });
    up = true;
    await userEvent.click(again);

    expect(await row(/Admin \(you\)/)).toBeInTheDocument();
  });
});
