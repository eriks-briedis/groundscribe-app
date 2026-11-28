/**
 * The account rules, checked before the server is asked.
 *
 * They mirror `docs/accounts.md` and the server's own wording, so a person sees
 * the same sentence whichever side notices. The server still decides: anything
 * it refuses is shown in its words.
 */

const LOGIN = /^[a-z0-9._-]{3,32}$/i;
export const MIN_PASSWORD_LENGTH = 12;

export function displayNameProblem(name: string): string | undefined {
  return name.trim() === '' ? 'Enter a name.' : undefined;
}

export function loginProblem(login: string): string | undefined {
  if (login.trim() === '') return 'Enter a sign-in name.';
  return LOGIN.test(login.trim())
    ? undefined
    : 'The sign-in name must be 3 to 32 characters: letters, digits, dot, hyphen or underscore.';
}

export function newPasswordProblem(password: string, login: string): string | undefined {
  if (password.length < MIN_PASSWORD_LENGTH) {
    return `The password must be at least ${MIN_PASSWORD_LENGTH} characters long.`;
  }
  if (password.toLowerCase() === login.trim().toLowerCase()) {
    return 'The password must not be the same as the sign-in name.';
  }
  return undefined;
}

export function repeatProblem(password: string, repeat: string): string | undefined {
  return password === repeat ? undefined : 'The two passwords do not match.';
}
