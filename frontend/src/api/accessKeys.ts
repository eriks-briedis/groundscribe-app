/** The signed-in person's access keys: for programs that add sources through `/mcp`. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type AccessKey = Schemas['AccessKeyOut'];
/** A key as it is made. The response that carries `key` is the only place the key appears. */
export type CreatedAccessKey = Schemas['CreatedAccessKey'];

/** Oldest first; no key is shown beyond its first characters. */
export async function listAccessKeys(): Promise<AccessKey[]> {
  return unwrap(await api.GET('/settings/access-keys')).keys;
}

export async function createAccessKey(name: string): Promise<CreatedAccessKey> {
  return unwrap(await api.POST('/settings/access-keys', { body: { name } }));
}

/** The key stops working at once. */
export async function revokeAccessKey(keyId: string): Promise<void> {
  unwrap(
    await api.DELETE('/settings/access-keys/{key_id}', { params: { path: { key_id: keyId } } }),
  );
}
