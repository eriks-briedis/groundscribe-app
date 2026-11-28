/** Where in `localStorage` each safety copy lives: by user, by project and by tab. */
import { currentTabId, randomId } from './tabId';

const PREFIX = 'groundscribe:unsaved:';

/** Every key of one user's copies for one project, whichever tab wrote them. */
export const keyPrefix = (userId: string, projectId: string) => `${PREFIX}${userId}:${projectId}:`;

/** The copy of this tab. */
export const ownKey = (userId: string, projectId: string) => keyPrefix(userId, projectId) + currentTabId();

/** A key no tab writes to: a copy moved here is out of the way of what this tab types. */
export const heldKey = (userId: string, projectId: string) => `${keyPrefix(userId, projectId)}held-${randomId()}`;

/** Where version 1 kept the copy: one per project, for whoever was using the browser. */
export const legacyKey = (projectId: string) => PREFIX + projectId;

/** Whose copy a key holds, and for which project; `null` for any other key, version 1's included. */
export function parseKey(key: string): { userId: string; projectId: string } | null {
  if (!key.startsWith(PREFIX)) return null;
  const parts = key.slice(PREFIX.length).split(':');
  const [userId, projectId] = parts;
  return parts.length === 3 && userId && projectId ? { userId, projectId } : null;
}
