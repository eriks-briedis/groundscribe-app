/**
 * Copies of the text that has not reached the server, kept in this browser.
 *
 * Saving can fail for reasons nobody controls (the network, the session, a
 * closed tab), and the writer's text must outlive all of them. Every tab keeps
 * a copy of its own, per user and article, so that one tab never replaces
 * what another typed and one user never sees another's text. Everything here
 * is best effort: storage can be full, switched off or damaged, and none of
 * that may ever throw into the editor.
 */
import type { StoredDocument } from '@/api/articles';

import { heldKey, keyPrefix, legacyKey, ownKey, parseKey } from './backupKeys';
import { sameDocument } from './sameDocument';

const VERSION = 2;

/** Copies for other articles that have not been touched for this long are the first to go when storage is full. */
const STALE_MS = 30 * 24 * 3600 * 1000;

interface BackupSnapshot {
  /** The etag of the server's document that the text was edited from. */
  baseEtag: string;
  document: StoredDocument;
}

export interface Backup extends BackupSnapshot {
  /** The storage key: what removes this copy. */
  key: string;
  /** Whether this tab writes it. */
  own: boolean;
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

function load(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string): boolean {
  try {
    localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

function keys(): string[] {
  try {
    return Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index)).filter((key) => key !== null);
  } catch {
    return [];
  }
}

/** What is stored at `key`, or `null` when there is nothing, or it was written by a version this one does not know. A damaged entry is removed. */
function read(key: string): Backup | null {
  const stored = load(key);
  if (stored === null) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(stored);
  } catch {
    parsed = null;
  }
  // Version 1 differs only in where it is kept, so it reads the same.
  if (isObject(parsed) && parsed.version !== VERSION && parsed.version !== 1) return null;
  if (!isObject(parsed) || typeof parsed.baseEtag !== 'string' || !isObject(parsed.document) || typeof parsed.storedAt !== 'string') {
    remove(key);
    return null;
  }
  return { key, own: false, baseEtag: parsed.baseEtag, document: parsed.document, storedAt: parsed.storedAt };
}

/** Every copy of the user's for the article, from any tab, the newest first. */
export function listBackups(userId: string, articleId: string): Backup[] {
  const prefix = keyPrefix(userId, articleId);
  const own = ownKey(userId, articleId);
  const found = [...keys().filter((key) => key.startsWith(prefix)), legacyKey(articleId)]
    .map((key) => read(key))
    .filter((backup) => backup !== null)
    .map((backup) => ({ ...backup, own: backup.key === own }));
  return found.sort((a, b) => Date.parse(b.storedAt) - Date.parse(a.storedAt));
}

/** Whether any tab kept a readable copy for the user and the article. */
export function hasBackup(userId: string, articleId: string): boolean {
  return listBackups(userId, articleId).length > 0;
}

/** Copies of this user's for other articles that nobody has touched for a month. */
function removeStale(userId: string, keepArticleId: string): void {
  const cutoff = Date.now() - STALE_MS;
  for (const key of keys()) {
    const owner = parseKey(key);
    if (owner?.userId !== userId || owner.articleId === keepArticleId) continue;
    const backup = read(key);
    if (backup !== null && Date.parse(backup.storedAt) < cutoff) remove(key);
  }
}

/** Replaces this tab's copy. When the browser refuses, old copies of other articles make room, once. False when it still refuses. */
export function writeBackup(userId: string, articleId: string, snapshot: BackupSnapshot): boolean {
  const key = ownKey(userId, articleId);
  const entry = JSON.stringify({ version: VERSION, ...snapshot, storedAt: new Date().toISOString() });
  if (store(key, entry)) return true;
  removeStale(userId, articleId);
  return store(key, entry);
}

/** Removes this tab's copy. */
export function clearBackup(userId: string, articleId: string): void {
  remove(ownKey(userId, articleId));
}

/** Removes every copy for the article, whichever tab wrote it: the article is gone, and nothing can be recovered into it. */
export function discardBackups(userId: string, articleId: string): void {
  for (const { key } of listBackups(userId, articleId)) remove(key);
}

/** Removes one copy, whichever tab wrote it. */
export function removeBackup(key: string): void {
  remove(key);
}

/** Removes this tab's copy only when it is the document that was saved: text typed since is not. */
export function clearBackupIfSaved(userId: string, articleId: string, saved: StoredDocument): void {
  const key = ownKey(userId, articleId);
  const backup = read(key);
  if (backup !== null && sameDocument(backup.document, saved)) remove(key);
}

/**
 * Moves this tab's copy to a key no tab writes, so that typing cannot replace
 * it. The copy as it is kept now, or `null` when this tab has none; it stays
 * where it was if the browser refuses the new key.
 */
export function holdOwnBackup(userId: string, articleId: string): Backup | null {
  const key = ownKey(userId, articleId);
  const backup = read(key);
  const stored = load(key);
  if (backup === null || stored === null) return null;
  const held = heldKey(userId, articleId);
  if (!store(held, stored)) return { ...backup, own: true };
  remove(key);
  return { ...backup, key: held };
}
