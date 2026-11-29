import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { AccessKey, CreatedAccessKey } from '@/api/accessKeys';
import { WRITER, backendFor, openApp } from '@/test/app';
import { noContent, refusal, type RecordedRequest } from '@/test/backend';

afterEach(() => vi.unstubAllGlobals());

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const LAPTOP: AccessKey = { id: 'k-1', name: 'Laptop', prefix: 'gsk_AbCd', created_at: ago(60 * 24 * 3), last_used_at: ago(60 * 24) };
const SERVER: AccessKey = { id: 'k-2', name: 'Build server', prefix: 'gsk_WxYz', created_at: ago(5), last_used_at: null };

const KEY = 'gsk_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdefghij';
const ENDPOINT = () => `${window.location.origin}/mcp`;

/** A backend whose list reflects what was made and revoked. */
function keysBackend(initial: AccessKey[], extra: Parameters<typeof backendFor>[1] = {}) {
  let list = initial;
  return backendFor(WRITER, {
    '/settings/access-keys': (request: RecordedRequest) => {
      if (request.method === 'GET') return { keys: list };
      const { name } = request.body as { name: string };
      const made: CreatedAccessKey = { id: 'k-new', name, prefix: KEY.slice(0, 8), created_at: ago(0), last_used_at: null, key: KEY };
      list = [...list, made];
      return new Response(JSON.stringify(made), { status: 201 });
    },
    '/settings/access-keys/k-1': () => {
      list = list.filter((key) => key.id !== 'k-1');
      return noContent();
    },
    ...extra,
  });
}

const row = (name: string) => screen.findByText(name).then((cell) => cell.closest('li') as HTMLElement);

async function makeKey(name: string) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText('Name'), `${name}{Enter}`);
  return user;
}

describe('the access keys screen', () => {
  it('says what a key is for, that it is shown once, and that a new password does not revoke it', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');

    const lead = (await screen.findByRole('heading', { name: 'Access keys', level: 1 })).nextElementSibling;
    expect(lead).toHaveTextContent('lets a program you run, such as a coding assistant, add sources to your projects');
    expect(lead).toHaveTextContent('shown once');
    expect(lead).toHaveTextContent('Changing your password does not revoke your keys');
    expect(screen.getByRole('heading', { name: 'What it cannot do' })).toBeInTheDocument();
  });

  it('lists each key with its first characters, when it was made and when it was last used', async () => {
    keysBackend([LAPTOP, SERVER]);
    openApp('/settings/access-keys');

    const laptop = await row('Laptop');
    expect(laptop).toHaveTextContent('gsk_AbCd… · Created 3 days ago · Last used yesterday');
    expect(within(laptop).getByRole('button', { name: 'Revoke Laptop' })).toHaveTextContent(/^Revoke$/);
    const server = await row('Build server');
    expect(server).toHaveTextContent('gsk_WxYz… · Created 5 minutes ago · Never used');
  });

  it('says when there are no keys', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');

    expect(await screen.findByText('You have no access keys.')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Access keys' })).not.toBeInTheDocument();
  });

  it('says the list could not be loaded and offers to try again', async () => {
    let up = false;
    backendFor(WRITER, { '/settings/access-keys': () => (up ? { keys: [LAPTOP] } : refusal(500, 'Internal Server Error')) });
    openApp('/settings/access-keys');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await screen.findByText('Laptop')).toBeInTheDocument();
  });

  it('makes a key and shows it once, with the address and a configuration that can be pasted as it is', async () => {
    const backend = keysBackend([]);
    openApp('/settings/access-keys');

    await makeKey('Laptop');

    const panel = await screen.findByRole('region', { name: 'New access key: Laptop' });
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/settings/access-keys', body: { name: 'Laptop' } });
    expect(panel).toHaveFocus();
    expect(panel).toHaveTextContent(KEY);
    expect(panel).toHaveTextContent('This key will not be shown again.');
    expect(panel).toHaveTextContent(ENDPOINT());
    const configuration = JSON.parse(within(panel).getByText(/"mcpServers"/).textContent ?? '') as unknown;
    expect(configuration).toEqual({
      mcpServers: { groundscribe: { type: 'http', url: ENDPOINT(), headers: { Authorization: `Bearer ${KEY}` } } },
    });
    expect(screen.getByLabelText('Name')).toHaveValue('');
    expect(await row('Laptop')).toHaveTextContent('Never used');
  });

  it('copies the key, the address and the configuration, and says so', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');
    const user = await makeKey('Laptop');
    const panel = await screen.findByRole('region', { name: 'New access key: Laptop' });

    await user.click(within(panel).getByRole('button', { name: 'Copy key' }));
    expect(await within(panel).findByText('Key copied.')).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe(KEY);

    await user.click(within(panel).getByRole('button', { name: 'Copy address' }));
    expect(await within(panel).findByText('Address copied.')).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe(ENDPOINT());

    await user.click(within(panel).getByRole('button', { name: 'Copy configuration' }));
    expect(await within(panel).findByText('Configuration copied.')).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toContain(`Bearer ${KEY}`);
  });

  it('asks for Ctrl+C when the clipboard is not available', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');
    const user = await makeKey('Laptop');
    vi.stubGlobal('navigator', { platform: 'Linux x86_64', clipboard: { writeText: () => Promise.reject(new Error('denied')) } });

    await user.click(await screen.findByRole('button', { name: 'Copy key' }));

    expect(await screen.findByText('Could not copy. The text is selected: press Ctrl+C.')).toBeInTheDocument();
  });

  it('removes the panel, and the key with it, when it is dismissed', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');
    const user = await makeKey('Laptop');

    await user.click(await screen.findByRole('button', { name: 'Dismiss' }));

    expect(screen.queryByRole('region', { name: /New access key/ })).not.toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(KEY);
  });

  it('keeps the key out of storage', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');
    await makeKey('Laptop');
    await screen.findByRole('region', { name: 'New access key: Laptop' });

    expect(JSON.stringify({ ...localStorage })).not.toContain(KEY);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(KEY);
  });

  it('does not keep the key when the page is left', async () => {
    keysBackend([]);
    openApp('/settings/access-keys');
    const user = await makeKey('Laptop');
    await screen.findByRole('region', { name: 'New access key: Laptop' });

    await user.click(screen.getByRole('link', { name: 'Password' }));
    await screen.findByRole('heading', { name: 'Password', level: 1 });
    await user.click(screen.getByRole('link', { name: 'Access keys' }));

    expect(await screen.findByText('Laptop')).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(KEY);
  });

  it('checks the name before asking the server', async () => {
    const backend = keysBackend([]);
    openApp('/settings/access-keys');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Make key' }));
    expect(screen.getByLabelText('Name')).toHaveAccessibleDescription(/The name must be 1 to 80 characters long\./);
    expect(screen.getByLabelText('Name')).toHaveFocus();

    await user.type(screen.getByLabelText('Name'), 'x'.repeat(81));
    await user.click(screen.getByRole('button', { name: 'Make key' }));
    expect(screen.getByLabelText('Name')).toHaveAccessibleDescription(/The name must be 1 to 80 characters long\./);
    expect(backend.commands).toHaveLength(0);
  });

  it('puts a refusal of the name beside the field and keeps what was typed', async () => {
    keysBackend([], {
      '/settings/access-keys': (request: RecordedRequest) =>
        request.method === 'GET' ? { keys: [] } : new Response(JSON.stringify({ detail: 'The name contains characters it cannot have.', field: 'name' }), { status: 422 }),
    });
    openApp('/settings/access-keys');

    await makeKey('Laptop');

    const name = await screen.findByLabelText('Name');
    expect(name).toHaveAccessibleDescription(/The name contains characters it cannot have\./);
    expect(name).toHaveValue('Laptop');
    expect(name).toHaveFocus();
  });

  it('shows the sentence of the limit as the server words it', async () => {
    const sentence = 'You can have up to 10 access keys. Revoke one to make another.';
    keysBackend([LAPTOP], {
      '/settings/access-keys': (request: RecordedRequest) =>
        request.method === 'GET' ? { keys: [LAPTOP] } : refusal(422, sentence),
    });
    openApp('/settings/access-keys');

    await makeKey('Eleventh');

    expect(await screen.findByRole('alert')).toHaveTextContent(sentence);
    expect(screen.getByLabelText('Name')).toHaveValue('Eleventh');
    expect(screen.queryByRole('region', { name: /New access key/ })).not.toBeInTheDocument();
  });

  it('asks before revoking, stating the consequence, and does nothing on Cancel', async () => {
    const backend = keysBackend([LAPTOP, SERVER]);
    openApp('/settings/access-keys');
    const user = userEvent.setup();

    await user.click(within(await row('Laptop')).getByRole('button', { name: 'Revoke Laptop' }));

    const dialog = screen.getByRole('dialog', { name: 'Revoke Laptop?' });
    expect(dialog).toHaveAccessibleDescription(/refused from its very next call/);
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
    expect(screen.getByText('Laptop')).toBeInTheDocument();
  });

  it('revokes the key once confirmed and shows the list as it now is', async () => {
    const backend = keysBackend([LAPTOP, SERVER]);
    openApp('/settings/access-keys');
    const user = userEvent.setup();

    await user.click(within(await row('Laptop')).getByRole('button', { name: 'Revoke Laptop' }));
    await user.click(screen.getByRole('button', { name: 'Revoke key' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Revoked Laptop.');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Revoke Laptop' })).not.toBeInTheDocument();
    expect(screen.getByText('Build server')).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/settings/access-keys/k-1' });
  });

  it('takes the panel away when the key it shows is revoked', async () => {
    keysBackend([], {
      '/settings/access-keys/k-new': () => noContent(),
    });
    openApp('/settings/access-keys');
    const user = await makeKey('Laptop');
    await screen.findByRole('region', { name: 'New access key: Laptop' });

    await user.click(within(await row('Laptop')).getByRole('button', { name: 'Revoke Laptop' }));
    await user.click(screen.getByRole('button', { name: 'Revoke key' }));

    await screen.findByRole('status');
    expect(screen.queryByRole('region', { name: /New access key/ })).not.toBeInTheDocument();
  });

  it('keeps the dialog open with the reason when revoking is refused', async () => {
    keysBackend([LAPTOP], { '/settings/access-keys/k-1': () => refusal(404, 'No such access key.') });
    openApp('/settings/access-keys');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Revoke Laptop' }));
    await user.click(screen.getByRole('button', { name: 'Revoke key' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('No such access key.');
  });
});
