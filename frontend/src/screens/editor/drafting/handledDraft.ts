/** Which draft this browser has dealt with, so that one that finished while the tab was closed is offered once and not again. */

const key = (projectId: string) => `groundscribe:draft-handled:${projectId}`;

/** The id of the draft job that was inserted, replaced, added or discarded last, or `null`. */
export function handledDraft(projectId: string): string | null {
  try {
    return localStorage.getItem(key(projectId));
  } catch {
    return null;
  }
}

/** A browser that refuses storage offers the draft again on the next visit, which is the safe way to be wrong. */
export function rememberHandledDraft(projectId: string, jobId: string): void {
  try {
    localStorage.setItem(key(projectId), jobId);
  } catch {
    // Offered again next time.
  }
}
