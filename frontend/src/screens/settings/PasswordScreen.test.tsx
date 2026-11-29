import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { WRITER, backendFor, openApp } from '@/test/app';
import { noContent, refusal } from '@/test/backend';

afterEach(() => vi.unstubAllGlobals());

async function change(current: string, next: string, repeat = next) {
  const user = userEvent.setup();
  if (current) await user.type(await screen.findByLabelText('Current password'), current);
  await user.type(await screen.findByLabelText('New password'), next);
  await user.type(screen.getByLabelText('Repeat new password'), `${repeat}{Enter}`);
}

describe('the password screen', () => {
  it('says whose password it is and what an administrator can and cannot do', async () => {
    backendFor(WRITER);
    openApp('/settings/password');

    expect(await screen.findByText('writer')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Forgot the current password?' })).toBeInTheDocument();
    expect(screen.getByText(/They cannot read your password/)).toBeInTheDocument();
  });

  it('marks all three fields as required', async () => {
    backendFor(WRITER);
    openApp('/settings/password');

    expect(await screen.findByLabelText('Current password')).toBeRequired();
    expect(screen.getByLabelText('New password')).toBeRequired();
    expect(screen.getByLabelText('Repeat new password')).toBeRequired();
  });

  it('changes the password on Enter, says what happened to the sessions and clears the form', async () => {
    const backend = backendFor(WRITER, { '/auth/password': () => noContent() });
    openApp('/settings/password');

    await change('the old passphrase', 'a new long passphrase');

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Password changed. Your other sessions were signed out. This one stays signed in.',
    );
    expect(backend.commands[0]?.body).toEqual({
      current_password: 'the old passphrase',
      new_password: 'a new long passphrase',
    });
    expect(screen.getByLabelText('Current password')).toHaveValue('');
    expect(screen.getByLabelText('New password')).toHaveValue('');
  });

  it('puts a wrong current password beside that field, focuses it and keeps what was typed', async () => {
    backendFor(WRITER, {
      '/auth/password': () => refusal(400, 'The current password is not correct.'),
    });
    openApp('/settings/password');

    await change('not the old one', 'a new long passphrase');

    const current = await screen.findByLabelText('Current password');
    expect(current).toHaveAccessibleDescription('The current password is not correct.');
    expect(current).toHaveFocus();
    expect(current).toHaveValue('not the old one');
    expect(screen.getByLabelText('New password')).toHaveValue('a new long passphrase');
    expect(screen.getByRole('button', { name: 'Change password' })).toBeEnabled();
  });

  it('puts the server’s refusal of the new password beside the new password', async () => {
    backendFor(WRITER, {
      '/auth/password': () => refusal(422, 'The password must be at most 256 characters long.'),
    });
    openApp('/settings/password');

    await change('the old passphrase', 'a new long passphrase');

    expect(await screen.findByLabelText('New password')).toHaveAccessibleDescription(
      /at most 256 characters long/,
    );
  });

  it('checks the rules before asking the server', async () => {
    const backend = backendFor(WRITER);
    openApp('/settings/password');

    await change('', 'short', 'other');

    expect(screen.getByLabelText('Current password')).toHaveAccessibleDescription(
      'Enter your current password.',
    );
    expect(screen.getByLabelText('New password')).toHaveAccessibleDescription(/at least 12 characters long/);
    expect(screen.getByLabelText('Repeat new password')).toHaveAccessibleDescription(
      'The two passwords do not match.',
    );
    expect(backend.commands).toHaveLength(0);
  });

  it('refuses a new password that is the sign-in name', async () => {
    const backend = backendFor({ ...WRITER, login: 'writer-writer' });
    openApp('/settings/password');

    await change('the old passphrase', 'Writer-Writer');

    expect(screen.getByLabelText('New password')).toHaveAccessibleDescription(
      /must not be the same as the sign-in name/,
    );
    expect(backend.commands).toHaveLength(0);
  });
});
