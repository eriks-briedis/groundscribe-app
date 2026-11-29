import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent } from '@/test/backend';

import { createAccessKey, listAccessKeys, revokeAccessKey, type AccessKey } from './accessKeys';
import { ApiError } from './client';

afterEach(() => vi.unstubAllGlobals());

const LAPTOP: AccessKey = { id: 'k-1', name: 'Laptop', prefix: 'gsk_AbCd', created_at: '2026-03-01T10:00:00Z', last_used_at: null };

describe('access keys', () => {
  it('lists the keys without unwrapping anything but the list', async () => {
    const backend = fakeBackend({ '/settings/access-keys': { keys: [LAPTOP] } });

    await expect(listAccessKeys()).resolves.toEqual([LAPTOP]);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/settings/access-keys' });
  });

  it('makes a key from a name and returns the key that came with it', async () => {
    const made = { ...LAPTOP, key: 'gsk_AbCdEfGh' };
    const backend = fakeBackend({ '/settings/access-keys': () => new Response(JSON.stringify(made), { status: 201 }) });

    await expect(createAccessKey('Laptop')).resolves.toEqual(made);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/settings/access-keys', body: { name: 'Laptop' } });
  });

  it('revokes a key by its id', async () => {
    const backend = fakeBackend({ '/settings/access-keys/k-1': () => noContent() });

    await expect(revokeAccessKey('k-1')).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/settings/access-keys/k-1' });
  });

  it('throws the server refusal with its sentence and the field it names', async () => {
    fakeBackend({
      '/settings/access-keys': () => new Response(JSON.stringify({ detail: 'The name must be 1 to 80 characters long.', field: 'name' }), { status: 422 }),
    });

    await expect(createAccessKey('')).rejects.toMatchObject({ status: 422, field: 'name', detail: 'The name must be 1 to 80 characters long.' });
    await expect(createAccessKey('')).rejects.toBeInstanceOf(ApiError);
  });
});
