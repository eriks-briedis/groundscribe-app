/** Account management, for administrators. Nothing here returns anything but account records. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type Account = Schemas['AdminUserOut'];
export type AccountStatus = Schemas['AccountStatus'];
export type NewAccount = Schemas['CreateUserRequest'];
/** A one-time link token. The response that carries it is the only place it appears. */
export type IssuedLink = Schemas['IssuedSetupToken'];

export async function listAccounts(): Promise<Account[]> {
  return unwrap(await api.GET('/admin/users'));
}

/** Creates an account with no password, and the link its owner sets one with. */
export async function createAccount(account: NewAccount): Promise<IssuedLink> {
  return unwrap(await api.POST('/admin/users', { body: account }));
}

export async function disableAccount(userId: string): Promise<Account> {
  return unwrap(
    await api.POST('/admin/users/{user_id}/disable', { params: { path: { user_id: userId } } }),
  );
}

export async function enableAccount(userId: string): Promise<Account> {
  return unwrap(
    await api.POST('/admin/users/{user_id}/enable', { params: { path: { user_id: userId } } }),
  );
}

/** Ends the account's sessions and issues a new one-time link; any earlier link stops working. */
export async function resetAccount(userId: string): Promise<IssuedLink> {
  return unwrap(
    await api.POST('/admin/users/{user_id}/reset', { params: { path: { user_id: userId } } }),
  );
}
