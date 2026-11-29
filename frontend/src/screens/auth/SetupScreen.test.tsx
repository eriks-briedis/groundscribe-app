import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ADMIN, address, firstRunBackend, openApp } from '@/test/app';
import { refusal } from '@/test/backend';

afterEach(() => vi.unstubAllGlobals());

async function fill(values: { name?: string; login?: string; password?: string; repeat?: string }) {
  const user = userEvent.setup();
  await screen.findByRole('heading', { name: 'Create the administrator account' });
  if (values.name) await user.type(screen.getByLabelText('Display name'), values.name);
  if (values.login) await user.type(screen.getByLabelText('Sign-in name'), values.login);
  if (values.password) await user.type(screen.getByLabelText('Password'), values.password);
  if (values.repeat) await user.type(screen.getByLabelText('Repeat password'), values.repeat);
  return user;
}

const VALID = { name: 'Admin', login: 'admin', password: 'a long passphrase', repeat: 'a long passphrase' };

describe('first-run setup', () => {
  it('starts in the first field', async () => {
    firstRunBackend();
    openApp('/setup');

    expect(await screen.findByLabelText('Display name')).toHaveFocus();
  });

  it('marks every field as required, and says what each one is for a password manager', async () => {
    firstRunBackend();
    openApp('/setup');

    expect(await screen.findByLabelText('Display name')).toBeRequired();
    expect(screen.getByLabelText('Sign-in name')).toBeRequired();
    expect(screen.getByLabelText('Password')).toBeRequired();
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'new-password');
    expect(screen.getByLabelText('Repeat password')).toBeRequired();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Create the administrator account');
  });

  it('creates the administrator on Enter and lands on Projects, signed in', async () => {
    const backend = firstRunBackend({ '/setup/admin': () => ADMIN });
    openApp('/setup');

    const user = await fill(VALID);
    await user.keyboard('{Enter}');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(address()).toBe('/projects');
    expect(screen.getByText('Admin · Administrator')).toBeInTheDocument();
    expect(backend.commands[0]?.body).toEqual({
      display_name: 'Admin',
      login: 'admin',
      password: 'a long passphrase',
    });
  });

  it('checks the rules before asking the server, beside each field, and focuses the first problem', async () => {
    const backend = firstRunBackend();
    openApp('/setup');

    const user = await fill({ name: 'Admin', login: 'ab', password: 'short', repeat: 'other' });
    await user.click(screen.getByRole('button', { name: 'Create administrator account' }));

    expect(screen.getByLabelText('Sign-in name')).toHaveAccessibleDescription(/3 to 32 characters/);
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(/at least 12 characters long/);
    expect(screen.getByLabelText('Repeat password')).toHaveAccessibleDescription(
      'The two passwords do not match.',
    );
    expect(screen.getByLabelText('Sign-in name')).toHaveFocus();
    expect(backend.commands).toHaveLength(0);
  });

  it('clears a field’s error as soon as the field is edited', async () => {
    firstRunBackend();
    openApp('/setup');

    const user = await fill({ name: 'Admin', login: 'ab' });
    await user.keyboard('{Enter}');
    expect(screen.getByLabelText('Sign-in name')).toBeInvalid();

    await user.type(screen.getByLabelText('Sign-in name'), 'c');

    expect(screen.getByLabelText('Sign-in name')).toBeValid();
  });

  it('shows the server’s own refusal and keeps what was typed', async () => {
    firstRunBackend({
      '/setup/admin': () => refusal(422, 'The name must be 1 to 200 characters long.'),
    });
    openApp('/setup');

    const user = await fill(VALID);
    await user.keyboard('{Enter}');

    expect(await screen.findByRole('alert')).toHaveTextContent('The name must be 1 to 200 characters long.');
    expect(screen.getByLabelText('Display name')).toHaveValue('Admin');
    expect(screen.getByLabelText('Password')).toHaveValue('a long passphrase');
    expect(screen.getByRole('button', { name: 'Create administrator account' })).toBeEnabled();
  });

  it('puts a validation error from the server beside the field it names', async () => {
    firstRunBackend({
      '/setup/admin': () =>
        refusal(422, [{ loc: ['body', 'display_name'], msg: 'String should have at most 1024 characters', type: 'string_too_long' }]),
    });
    openApp('/setup');

    const user = await fill(VALID);
    await user.keyboard('{Enter}');

    expect(await screen.findByLabelText('Display name')).toHaveAccessibleDescription(
      'String should have at most 1024 characters',
    );
  });

  it('disables the button while the account is being created', async () => {
    let finish: (value: unknown) => void = () => undefined;
    firstRunBackend({ '/setup/admin': () => new Promise((resolve) => (finish = resolve)) });
    openApp('/setup');

    const user = await fill(VALID);
    await user.keyboard('{Enter}');

    expect(await screen.findByRole('button', { name: 'Creating the account…' })).toBeDisabled();
    finish(ADMIN);
    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
  });

  it('goes to sign-in when somebody else created the first account meanwhile', async () => {
    let closed = false;
    firstRunBackend({
      '/auth/status': () => ({ setup_required: !closed, user: null }),
      '/setup/admin': () => {
        closed = true;
        return refusal(409, 'Setup is closed.');
      },
    });
    openApp('/setup');

    const user = await fill(VALID);
    await user.keyboard('{Enter}');

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(address()).toBe('/sign-in');
  });
});
