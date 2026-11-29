import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal } from '@/test/backend';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function signInAs(login: string, password: string, user = userEvent.setup()) {
  await user.type(await screen.findByLabelText('Sign-in name'), login);
  await user.type(screen.getByLabelText('Password'), `${password}{Enter}`);
  return user;
}

describe('sign-in', () => {
  it('starts in the sign-in name and explains the three ways in', async () => {
    backendFor(null);
    openApp('/sign-in');

    expect(await screen.findByLabelText('Sign-in name')).toHaveFocus();
    expect(screen.getByText('New here?')).toBeInTheDocument();
    expect(screen.getByText('Forgot your password?')).toBeInTheDocument();
    expect(screen.getByText('Too many wrong attempts')).toBeInTheDocument();
    expect(screen.getByText(/This server sends no email\./)).toBeInTheDocument();
  });

  it('marks both fields as required, and lets a password manager fill them', async () => {
    backendFor(null);
    openApp('/sign-in');

    const name = await screen.findByLabelText('Sign-in name');
    expect(name).toBeRequired();
    expect(name).toHaveAttribute('autocomplete', 'username');
    expect(screen.getByLabelText('Password')).toBeRequired();
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password');
  });

  it('ties the message about an empty field to the field and announces it', async () => {
    backendFor(null);
    openApp('/sign-in');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Sign in' }));

    const name = screen.getByLabelText('Sign-in name');
    expect(name).toBeInvalid();
    expect(name).toHaveAccessibleDescription('Enter your sign-in name.');
    expect(screen.getAllByRole('alert').map((alert) => alert.textContent)).toContain('Enter your sign-in name.');
  });

  it('signs in on Enter and lands on Projects', async () => {
    const backend = backendFor(null, { '/auth/sign-in': () => WRITER });
    openApp('/sign-in');

    await signInAs(' writer ', 'a long passphrase');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(address()).toBe('/projects');
    expect(backend.commands[0]?.body).toEqual({ login: 'writer', password: 'a long passphrase' });
  });

  it('shows the server’s generic refusal, keeps the name and continues in the password', async () => {
    backendFor(null, {
      '/auth/sign-in': () => refusal(401, 'The sign-in name or password is not correct.'),
    });
    openApp('/sign-in');

    await signInAs('writer', 'not the password');

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The sign-in name or password is not correct.',
    );
    expect(address()).toBe('/sign-in');
    expect(screen.getByLabelText('Sign-in name')).toHaveValue('writer');
    expect(screen.getByLabelText('Sign-in name')).toBeValid();
    expect(screen.getByLabelText('Password')).toHaveFocus();
  });

  it('tells a disabled account that it is disabled', async () => {
    backendFor(null, {
      '/auth/sign-in': () => refusal(403, 'This account is disabled. Ask an administrator to enable it.'),
    });
    openApp('/sign-in');

    await signInAs('writer', 'a long passphrase');

    expect(await screen.findByRole('alert')).toHaveTextContent('This account is disabled.');
  });

  it('asks for both fields before asking the server', async () => {
    const backend = backendFor(null);
    openApp('/sign-in');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign in' }));

    expect(screen.getByLabelText('Sign-in name')).toHaveAccessibleDescription('Enter your sign-in name.');
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription('Enter your password.');
    expect(backend.commands).toHaveLength(0);
  });

  it('counts down to when a paused sign-in opens again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    backendFor(null, {
      '/auth/sign-in': () =>
        refusal(429, 'Too many failed sign-in attempts. Wait a while, then try again.', {
          'Retry-After': '900',
        }),
    });
    openApp('/sign-in');

    await signInAs('writer', 'not the password', userEvent.setup({ advanceTimers: vi.advanceTimersByTime }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Too many failed sign-in attempts.');
    expect(screen.getByRole('timer')).toHaveTextContent('Sign-in opens again in 15 min 00 s.');

    act(() => void vi.advanceTimersByTime(61_000));
    expect(screen.getByRole('timer')).toHaveTextContent('Sign-in opens again in 13 min 59 s.');

    act(() => void vi.advanceTimersByTime(14 * 60_000));
    expect(screen.queryByRole('timer')).not.toBeInTheDocument();
    expect(screen.getByText('Sign-in is open again.')).toBeInTheDocument();
  });

  it('says the server is busy when it is, and lets the person try again', async () => {
    backendFor(null, { '/auth/sign-in': () => refusal(503, 'the database is busy', { 'Retry-After': '5' }) });
    openApp('/sign-in');

    await signInAs('writer', 'a long passphrase');

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The server is busy and nothing was changed. Try again in a moment.',
    );
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled();
  });
});
