/**
 * Files waiting for a screen that is about to open to send them.
 *
 * A drop on the Projects screen creates the project and moves on at once; the
 * Sources screen then does the uploading. Plain memory is enough because the
 * hand-over happens within one page, and a `File` cannot be stored anywhere else.
 */
const waiting = new Map<string, File[]>();

export function stash(projectId: string, files: readonly File[]): void {
  waiting.set(projectId, [...(waiting.get(projectId) ?? []), ...files]);
}

/** What is waiting for the project, which is then no longer waiting. */
export function take(projectId: string): File[] {
  const files = waiting.get(projectId) ?? [];
  waiting.delete(projectId);
  return files;
}
