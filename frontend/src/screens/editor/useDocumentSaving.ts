import { useEffect, useState, useSyncExternalStore } from 'react';

import { DocumentSaver, type SavedCopy, type SavingView, type SendDocument } from './documentSaver';

export interface DocumentSaving extends SavingView {
  /** The editor's newest text. */
  change: DocumentSaver['change'];
  /** Ctrl+S: save at once and keep a version. */
  saveNow: DocumentSaver['saveNow'];
  retryNow: DocumentSaver['retryNow'];
  /** After a conflict: send this tab's text over the newer copy. */
  keepMine: DocumentSaver['keepMine'];
  /** After a conflict: the newer copy was loaded into the editor. */
  adopt: DocumentSaver['adopt'];
}

interface SavingDependencies {
  send?: SendDocument;
}

/**
 * Autosaves one article, and tells the screen where that stands.
 *
 * The timers are the global ones, which a test replaces with fake timers; the
 * request is `saveDocument` unless a test sends another.
 */
export function useDocumentSaving(
  projectId: string,
  opened: SavedCopy,
  { send }: SavingDependencies = {},
): DocumentSaving {
  const [saver] = useState(() => new DocumentSaver(projectId, opened, send));
  const view = useSyncExternalStore(saver.subscribe, saver.snapshot);
  useEffect(() => saver.attach(), [saver]);

  const { change, saveNow, retryNow, keepMine, adopt } = saver;
  return { ...view, change, saveNow, retryNow, keepMine, adopt };
}
