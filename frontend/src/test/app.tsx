/** The whole application at an address, against a fake backend with somebody (or nobody) signed in. */
import { render, type RenderResult } from '@testing-library/react';

import type { User } from '@/api/auth';
import { App } from '@/app/App';

import { fakeBackend, type FakeBackend } from './backend';

export const ADMIN: User = {
  id: 'u-admin',
  login: 'admin',
  display_name: 'Admin',
  role: 'administrator',
};

export const WRITER: User = { id: 'u-writer', login: 'writer', display_name: 'Writer', role: 'user' };

export const WRITER2: User = { id: 'u-writer2', login: 'writer2', display_name: 'Writer Two', role: 'user' };

type Routes = Parameters<typeof fakeBackend>[0];

/** A backend where `user` is signed in (`null`: nobody is), answering `routes` as well. Home lists no projects unless told otherwise. */
export function backendFor(user: User | null, routes: Routes = {}): FakeBackend {
  return fakeBackend({ '/auth/status': { setup_required: false, user }, '/projects': [], ...routes });
}

/** A backend for an installation with no accounts yet. */
export function firstRunBackend(routes: Routes = {}): FakeBackend {
  return fakeBackend({ '/auth/status': { setup_required: true, user: null }, ...routes });
}

export function openApp(path: string): RenderResult {
  window.history.replaceState(null, '', path);
  return render(<App />);
}

/** Where the application now is, query included. */
export function address(): string {
  return `${window.location.pathname}${window.location.search}`;
}
