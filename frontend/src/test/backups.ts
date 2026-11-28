/** The safety copies of a test's browser, as the editor's storage module lists them. */
import type { StoredDocument } from '@/api/projects';
import { listBackups } from '@/screens/editor/localBackup';

/** The copy this tab keeps for the user and the project, or `null`. */
export function ownBackup(userId: string, projectId: string) {
  return listBackups(userId, projectId).find((backup) => backup.own) ?? null;
}

/** A copy another tab of the same browser kept, as that tab's storage entry. */
export function plantBackup(
  userId: string,
  projectId: string,
  tabId: string,
  copy: { baseEtag: string; document: StoredDocument; storedAt: string },
) {
  localStorage.setItem(`groundscribe:unsaved:${userId}:${projectId}:${tabId}`, JSON.stringify({ version: 2, ...copy }));
}
