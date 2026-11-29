import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ADMIN, WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';

afterEach(() => vi.unstubAllGlobals());

const link = (purpose: 'setup' | 'reset') => ({ display_name: 'Writer', login: 'writer', purpose });

async function choose(password: string, repeat = password) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText('Password'), password);
  await user.type(screen.getByLabelText('Repeat password'), `${repeat}{Enter}`);
}

describe('a one-time link', () => {
  it('says whose account it sets up, and starts in the password', async () => {
    backendFor(null, { '/setup/tokens/tok-1': link('setup') });
    openApp('/setup/tok-1');

    expect(await screen.findByRole('heading', { name: 'Set up your account' })).toBeInTheDocument();
    expect(screen.getByText('Writer')).toBeInTheDocument();
    expect(screen.getByText('writer')).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toHaveFocus();
  });

  it('marks both password fields as required, under the one heading of the page', async () => {
    backendFor(null, { '/setup/tokens/tok-1': link('setup') });
    openApp('/setup/tok-1');

    expect(await screen.findByLabelText('Password')).toBeRequired();
    expect(screen.getByLabelText('Repeat password')).toBeRequired();
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
  });

  it('says so when it resets a password instead', async () => {
    backendFor(null, { '/setup/tokens/tok-1': link('reset') });
    openApp('/setup/tok-1');

    expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change password and sign in' })).toBeInTheDocument();
  });

  it('sets the password, signs the person in and lands on Projects', async () => {
    const backend = backendFor(null, {
      '/setup/tokens/tok-1': (request: RecordedRequest) => (request.method === 'GET' ? link('setup') : WRITER),
    });
    openApp('/setup/tok-1');

    await choose('a long passphrase');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(address()).toBe('/projects');
    expect(screen.getByText('Writer')).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({
      path: '/setup/tokens/tok-1',
      body: { password: 'a long passphrase' },
    });
  });

  it('replaces whoever was signed in with the person the link is for', async () => {
    backendFor(ADMIN, {
      '/setup/tokens/tok-1': (request: RecordedRequest) => (request.method === 'GET' ? link('setup') : WRITER),
    });
    openApp('/setup/tok-1');

    await choose('a long passphrase');

    await screen.findByRole('heading', { name: 'Projects' });
    expect(screen.queryByText('Admin · Administrator')).not.toBeInTheDocument();
  });

  it('checks the password rules beside the fields before asking the server', async () => {
    const backend = backendFor(null, { '/setup/tokens/tok-1': link('setup') });
    openApp('/setup/tok-1');

    await choose('writer', 'different');

    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(/at least 12 characters long/);
    expect(screen.getByLabelText('Repeat password')).toHaveAccessibleDescription(
      'The two passwords do not match.',
    );
    expect(backend.commands).toHaveLength(0);
  });

  it('puts the server’s refusal of a password beside the password', async () => {
    backendFor(null, {
      '/setup/tokens/tok-1': (request: RecordedRequest) =>
        request.method === 'GET'
          ? link('setup')
          : refusal(422, 'The password must not be the same as the sign-in name.'),
    });
    openApp('/setup/tok-1');

    await choose('a long passphrase');

    expect(await screen.findByLabelText('Password')).toHaveAccessibleDescription(
      /must not be the same as the sign-in name/,
    );
    expect(screen.getByLabelText('Password')).toHaveValue('a long passphrase');
  });

  it('is a dead end, pointing at an administrator, when unknown, used or expired', async () => {
    backendFor(null, {
      '/setup/tokens/gone': () =>
        refusal(404, 'This link is not valid. It may have been used already, or expired.'),
    });
    openApp('/setup/gone');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('This link does not work');
    expect(alert).toHaveTextContent('It may have been used already, or expired.');
    expect(alert).toHaveTextContent('Ask an administrator for a new link.');
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to sign in' })).toHaveAttribute('href', '/sign-in');
  });

  it('offers to try again when the link could not be looked up', async () => {
    let up = false;
    backendFor(null, {
      '/setup/tokens/tok-1': () => (up ? link('setup') : refusal(500, 'Internal Server Error')),
    });
    openApp('/setup/tok-1');

    const again = await screen.findByRole('button', { name: 'Try again' });
    up = true;
    await userEvent.click(again);

    expect(await screen.findByRole('heading', { name: 'Set up your account' })).toBeInTheDocument();
  });
});
