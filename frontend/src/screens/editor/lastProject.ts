const KEY = 'groundscribe:last-project';

/** So that a later start can open the project the person was last in. */
export function rememberProject(projectId: string): void {
  try {
    localStorage.setItem(KEY, projectId);
  } catch {
    // Storage can be blocked or full; remembering is a convenience, not something to fail over.
  }
}

/** The project the person was last in, if one was remembered and storage can be read. */
export function lastProject(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** Drops the memory of `projectId` when it is the one remembered, because it no longer exists. */
export function forgetProject(projectId: string): void {
  try {
    if (localStorage.getItem(KEY) === projectId) localStorage.removeItem(KEY);
  } catch {
    // As above: a memory that cannot be changed is left as it is.
  }
}
