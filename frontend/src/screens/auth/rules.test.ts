import { describe, expect, it } from 'vitest';

import { displayNameProblem, loginProblem, newPasswordProblem, repeatProblem } from './rules';

describe('the account rules checked in the browser', () => {
  it('accept a sign-in name of 3 to 32 letters, digits, dots, hyphens and underscores', () => {
    expect(loginProblem('writer')).toBeUndefined();
    expect(loginProblem('Writer_2.x-y')).toBeUndefined();
    expect(loginProblem('a'.repeat(32))).toBeUndefined();
  });

  it('refuse a sign-in name that is too short, too long or has other characters', () => {
    expect(loginProblem('ab')).toMatch(/3 to 32 characters/);
    expect(loginProblem('a'.repeat(33))).toMatch(/3 to 32 characters/);
    expect(loginProblem('writer two')).toMatch(/3 to 32 characters/);
    expect(loginProblem('  ')).toBe('Enter a sign-in name.');
  });

  it('ask for a password of at least 12 characters that is not the sign-in name', () => {
    expect(newPasswordProblem('elevenchars', 'writer')).toMatch(/at least 12/);
    expect(newPasswordProblem('writer-writer', 'Writer-Writer')).toMatch(/same as the sign-in name/);
    expect(newPasswordProblem('a long passphrase', 'writer')).toBeUndefined();
  });

  it('ask for the same password twice, and for a name', () => {
    expect(repeatProblem('a long passphrase', 'a long passphrasf')).toBe('The two passwords do not match.');
    expect(repeatProblem('a long passphrase', 'a long passphrase')).toBeUndefined();
    expect(displayNameProblem(' ')).toBe('Enter a name.');
  });
});
