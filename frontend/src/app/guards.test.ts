import { describe, expect, it } from 'vitest';

import { ADMIN } from '@/test/app';

import { redirectFor, returnPath, signInPath } from './guards';

const firstRun = { setupRequired: true, user: null, departure: 'none' } as const;
const signedOut = { setupRequired: false, user: null, departure: 'none' } as const;
const signedIn = { setupRequired: false, user: ADMIN, departure: 'none' } as const;

describe('redirectFor', () => {
  it('sends everything but the first-run screen to it while there are no accounts', () => {
    expect(redirectFor('user', firstRun, '/projects', '')).toBe('/setup');
    expect(redirectFor('guest', firstRun, '/sign-in', '')).toBe('/setup');
    expect(redirectFor('anyone', firstRun, '/setup/token', '')).toBe('/setup');
    expect(redirectFor('first-run', firstRun, '/setup', '')).toBeNull();
  });

  it('closes the first-run screen once an account exists', () => {
    expect(redirectFor('first-run', signedOut, '/setup', '')).toBe('/sign-in');
    expect(redirectFor('first-run', signedIn, '/setup', '')).toBe('/projects');
  });

  it('sends a signed-out person to sign-in, remembering where they were going', () => {
    expect(redirectFor('user', signedOut, '/settings/sessions', '')).toBe(
      '/sign-in?next=%2Fsettings%2Fsessions',
    );
    expect(redirectFor('admin', signedOut, '/settings/accounts', '')).toBe(
      '/sign-in?next=%2Fsettings%2Faccounts',
    );
  });

  it('does not send someone who signed out back to the page they left', () => {
    const left = { ...signedOut, departure: 'signed-out' } as const;

    expect(redirectFor('user', left, '/settings/sessions', '')).toBe('/sign-in');
  });

  it('takes a signed-in person from sign-in to where they were going', () => {
    expect(redirectFor('guest', signedIn, '/sign-in', '?next=%2Fsettings%2Fsessions')).toBe(
      '/settings/sessions',
    );
    expect(redirectFor('guest', signedIn, '/sign-in', '')).toBe('/projects');
    expect(redirectFor('guest', signedOut, '/sign-in', '')).toBeNull();
  });

  it('lets a one-time link be opened signed in or not', () => {
    expect(redirectFor('anyone', signedOut, '/setup/token', '')).toBeNull();
    expect(redirectFor('anyone', signedIn, '/setup/token', '')).toBeNull();
  });
});

describe('returnPath', () => {
  it('accepts only a path inside the application', () => {
    expect(returnPath('?next=%2Fprojects%2Fp1%2Feditor')).toBe('/projects/p1/editor');
    expect(returnPath('?next=https%3A%2F%2Fexample.com')).toBe('/projects');
    expect(returnPath('?next=%2F%2Fexample.com')).toBe('/projects');
    expect(returnPath('?next=%2F%5Cexample.com')).toBe('/projects');
    expect(returnPath('?next=%2Fsign-in')).toBe('/projects');
    expect(returnPath('')).toBe('/projects');
  });

  it('ignores an address the browser would read as another site or refuse to go to', () => {
    // A tab or line break is dropped by the URL parser, which leaves `//evil.example`.
    expect(returnPath('?next=%2F%09%2Fevil.example')).toBe('/projects');
    expect(returnPath('?next=%2F%0A%2Fevil.example')).toBe('/projects');
    expect(returnPath('?next=%2F%0D%2Fevil.example%2Fpath')).toBe('/projects');
    expect(returnPath('?next=%2Fprojects%00')).toBe('/projects');
    expect(returnPath('?next=%2Fsettings%2Fpassword%3Ftab%3D1%23top')).toBe('/settings/password?tab=1#top');
  });
});

describe('signInPath', () => {
  it('leaves out a return address that is where sign-in leads anyway', () => {
    expect(signInPath('/projects')).toBe('/sign-in');
    expect(signInPath('/settings/password?tab=1')).toBe('/sign-in?next=%2Fsettings%2Fpassword%3Ftab%3D1');
  });
});
