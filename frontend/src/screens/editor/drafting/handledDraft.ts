/** Which draft this browser has dealt with, so that one that finished while the tab was closed is offered once and not again. */

const key = (articleId: string) => `groundscribe:draft-handled:${articleId}`;

/** The id of the draft job that was inserted, replaced, added or discarded last, or `null`. */
export function handledDraft(articleId: string): string | null {
  try {
    return localStorage.getItem(key(articleId));
  } catch {
    return null;
  }
}

/** Drops what was kept for an article that no longer exists. */
export function forgetHandledDraft(articleId: string): void {
  try {
    localStorage.removeItem(key(articleId));
  } catch {
    // Nothing was kept, or it stays where it is.
  }
}

/** A browser that refuses storage offers the draft again on the next visit, which is the safe way to be wrong. */
export function rememberHandledDraft(articleId: string, jobId: string): void {
  try {
    localStorage.setItem(key(articleId), jobId);
  } catch {
    // Offered again next time.
  }
}
