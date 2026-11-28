/** Signing in and out, the signed-in person's own password and sessions, and the setup links. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type User = Schemas['UserOut'];
export type Role = Schemas['Role'];
export type AuthStatus = Schemas['AuthStatus'];
export type Session = Schemas['SessionOut'];
export type SetupLink = Schemas['SetupLinkOut'];
export type NewAdministrator = Schemas['SetupAdminRequest'];

/** Who is signed in, and whether the installation still needs its first account. Also issues the CSRF cookie. */
export async function getAuthStatus(): Promise<AuthStatus> {
  return unwrap(await api.GET('/auth/status'));
}

export async function signIn(login: string, password: string): Promise<User> {
  // 401 here is a wrong name or password, not a session that ended.
  return unwrap(await api.POST('/auth/sign-in', { body: { login, password } }), {
    expectSession: false,
  });
}

export async function signOut(): Promise<void> {
  unwrap(await api.POST('/auth/sign-out'), { expectSession: false });
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  unwrap(
    await api.POST('/auth/password', {
      body: { current_password: currentPassword, new_password: newPassword },
    }),
  );
}

export async function listSessions(): Promise<Session[]> {
  return unwrap(await api.GET('/auth/sessions'));
}

export async function revokeSession(sessionId: string): Promise<void> {
  unwrap(
    await api.DELETE('/auth/sessions/{session_id}', {
      params: { path: { session_id: sessionId } },
    }),
  );
}

/** Ends every session but this one; resolves to how many ended. */
export async function revokeOtherSessions(): Promise<number> {
  return unwrap(await api.POST('/auth/sessions/revoke-others')).revoked;
}

/** First run only: creates the administrator and signs them in. */
export async function createAdministrator(account: NewAdministrator): Promise<User> {
  return unwrap(await api.POST('/setup/admin', { body: account }));
}

/** Whose password a one-time link sets; 404 when it is unknown, used or expired. */
export async function getSetupLink(token: string): Promise<SetupLink> {
  return unwrap(await api.GET('/setup/tokens/{token}', { params: { path: { token } } }));
}

/** Sets the password the link is for and signs that person in. */
export async function redeemSetupLink(token: string, password: string): Promise<User> {
  return unwrap(
    await api.POST('/setup/tokens/{token}', { params: { path: { token } }, body: { password } }),
  );
}
