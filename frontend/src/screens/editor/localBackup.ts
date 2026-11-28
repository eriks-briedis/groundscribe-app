/**
 * A copy of the text that has not reached the server, kept in this browser.
 *
 * Saving can fail for reasons nobody controls (the network, the session, a
 * closed tab), and the writer's text must outlive all of them. Everything
 * here is best effort: storage can be full, switched off or damaged, and none
 * of that may ever throw into the editor.
 */
import type { StoredDocument } from '@/api/projects';

const VERSION = 1;

const keyOf = (projectId: string) => `groundscribe:unsaved:${projectId}`;

interface BackupSnapshot {
  /** The etag of the server's document that the text was edited from. */
  baseEtag: string;
  document: StoredDocument;
}

interface Backup extends BackupSnapshot {
  /** When the copy was written, as an ISO time. */
  storedAt: string;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function remove(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch {
    // Nothing more can be done about storage that refuses; the entry is ignored when read.
  }
}

/** The copy kept for the project, or `null` when there is none or it cannot be read. A damaged entry is removed. */
export function readBackup(projectId: string): Backup | null {
  const key = keyOf(projectId);
  let stored: string | null;
  try {
    stored = localStorage.getItem(key);
  } catch {
    return null;
  }
  if (stored === null) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(stored);
  } catch {
    parsed = null;
  }
  if (isObject(parsed) && parsed.version !== VERSION) return null;
  if (!isObject(parsed) || typeof parsed.baseEtag !== 'string' || !isObject(parsed.document) || typeof parsed.storedAt !== 'string') {
    remove(key);
    return null;
  }
  return { baseEtag: parsed.baseEtag, document: parsed.document, storedAt: parsed.storedAt };
}

/** Whether a readable copy is kept for the project. */
export function hasBackup(projectId: string): boolean {
  return readBackup(projectId) !== null;
}

/** Replaces the copy. False when the browser refused it. */
export function writeBackup(projectId: string, snapshot: BackupSnapshot): boolean {
  try {
    const entry = { version: VERSION, ...snapshot, storedAt: new Date().toISOString() };
    localStorage.setItem(keyOf(projectId), JSON.stringify(entry));
    return true;
  } catch {
    return false;
  }
}

export function clearBackup(projectId: string): void {
  remove(keyOf(projectId));
}
