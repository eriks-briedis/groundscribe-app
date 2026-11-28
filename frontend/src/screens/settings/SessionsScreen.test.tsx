import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Session } from '@/api/auth';
import { WRITER, backendFor, openApp } from '@/test/app';
import { noContent, refusal } from '@/test/backend';

afterEach(() => vi.unstubAllGlobals());

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
const EXPIRES = new Date(Date.now() + 14 * 24 * 60 * 60_000).toISOString();

function sessions(): Session[] {
  return [
    { id: 's-here', label: 'Chrome on macOS', created_at: ago(3), last_seen_at: ago(0), current: true, expires_at: EXPIRES },
    { id: 's-other', label: 'Firefox on Linux', created_at: ago(60 * 24 * 7), last_seen_at: ago(60 * 24), current: false, expires_at: EXPIRES },
    { id: 's-old', label: 'Safari on iOS', created_at: ago(60 * 24 * 30), last_seen_at: ago(60 * 24 * 30), current: false, expires_at: EXPIRES },
  ];
}

const row = (label: string) => screen.findByText(label).then((cell) => cell.closest('li') as HTMLElement);

describe('the sessions screen', () => {
  it('lists each session with when it was started and last used, and marks this one', async () => {
    backendFor(WRITER, { '/auth/sessions': sessions() });
    openApp('/settings/sessions');

    const here = await row('Chrome on macOS');
    expect(here).toHaveTextContent('Signed in 3 minutes ago · active now');
    expect(within(here).getByText('This session')).toBeInTheDocument();
    expect(within(here).queryByRole('button')).not.toBeInTheDocument();

    const other = await row('Firefox on Linux');
    expect(other).toHaveTextContent('Signed in last week · last active yesterday');
    expect(within(other).getByText('yesterday')).toHaveAttribute('title', expect.stringMatching(/\d{4}/));
  });

  it('explains when sessions end without naming a number the server could change', async () => {
    backendFor(WRITER, { '/auth/sessions': sessions() });
    openApp('/settings/sessions');

    expect(await screen.findByText('After a period without use')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Work in progress is safe' })).toBeInTheDocument();
  });

  it('signs one session out and shows the list as it now is', async () => {
    let list = sessions();
    const backend = backendFor(WRITER, {
      '/auth/sessions': () => list,
      '/auth/sessions/s-other': () => {
        list = list.filter((session) => session.id !== 's-other');
        return noContent();
      },
    });
    openApp('/settings/sessions');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out Firefox on Linux' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Signed out Firefox on Linux.');
    expect(screen.queryByRole('button', { name: 'Sign out Firefox on Linux' })).not.toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/auth/sessions/s-other' });
  });

  it('signs out everywhere else in one step', async () => {
    let list = sessions();
    const backend = backendFor(WRITER, {
      '/auth/sessions': () => list,
      '/auth/sessions/revoke-others': () => {
        list = list.filter((session) => session.current);
        return { revoked: 2 };
      },
    });
    openApp('/settings/sessions');
    await row('Firefox on Linux');

    await userEvent.click(screen.getByRole('button', { name: 'Sign out everywhere else' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Signed out 2 other sessions.');
    expect(backend.commands[0]?.path).toBe('/auth/sessions/revoke-others');
    expect(await screen.findByText('You are not signed in anywhere else.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign out everywhere else' })).toBeDisabled();
  });

  it('has nothing to sign out when this is the only session', async () => {
    backendFor(WRITER, { '/auth/sessions': sessions().slice(0, 1) });
    openApp('/settings/sessions');

    expect(await screen.findByText('You are not signed in anywhere else.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign out everywhere else' })).toBeDisabled();
  });

  it('says why a sign-out did not happen', async () => {
    backendFor(WRITER, {
      '/auth/sessions': sessions(),
      '/auth/sessions/s-other': () => refusal(404, 'No such session.'),
    });
    openApp('/settings/sessions');

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out Firefox on Linux' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('No such session.');
  });

  it('says the list could not be loaded and offers to try again', async () => {
    let up = false;
    backendFor(WRITER, {
      '/auth/sessions': () => (up ? sessions() : refusal(500, 'Internal Server Error')),
    });
    openApp('/settings/sessions');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await screen.findByText('Chrome on macOS')).toBeInTheDocument();
  });
});
