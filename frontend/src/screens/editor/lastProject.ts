const KEY = 'groundscribe:last-project';

/** So that a later start can open the project the person was last in. */
export function rememberProject(projectId: string): void {
  try {
    localStorage.setItem(KEY, projectId);
  } catch {
    // Storage can be blocked or full; remembering is a convenience, not something to fail over.
  }
}
