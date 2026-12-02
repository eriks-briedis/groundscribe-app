/**
 * Where in `localStorage` each safety copy lives: by user, by article and by tab. The one article of a project
 * that was made before projects held several has the project's id, so the copies kept under it are still its own.
 */
import { currentTabId, randomId } from './tabId';

const PREFIX = 'groundscribe:unsaved:';

/** Every key of one user's copies for one article, whichever tab wrote them. */
export const keyPrefix = (userId: string, articleId: string) => `${PREFIX}${userId}:${articleId}:`;

/** The copy of this tab. */
export const ownKey = (userId: string, articleId: string) => keyPrefix(userId, articleId) + currentTabId();

/** A key no tab writes to: a copy moved here is out of the way of what this tab types. */
export const heldKey = (userId: string, articleId: string) => `${keyPrefix(userId, articleId)}held-${randomId()}`;

/** Where version 1 kept the copy: one per article, for whoever was using the browser. */
export const legacyKey = (articleId: string) => PREFIX + articleId;

/** Whose copy a key holds, and for which article; `null` for any other key, version 1's included. */
export function parseKey(key: string): { userId: string; articleId: string } | null {
  if (!key.startsWith(PREFIX)) return null;
  const parts = key.slice(PREFIX.length).split(':');
  const [userId, articleId] = parts;
  return parts.length === 3 && userId && articleId ? { userId, articleId } : null;
}
