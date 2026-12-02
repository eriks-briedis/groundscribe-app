import { useEffect, useState, useSyncExternalStore } from 'react';

import type { ArticleRef } from '@/api/articles';

import { DocumentSaver, type SavedCopy, type SaverDependencies, type SavingView } from './documentSaver';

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
  /** Before leaving for another screen: sends what is unsent, and waits a few seconds at most. */
  saveBeforeLeaving: DocumentSaver['saveBeforeLeaving'];
  /** Before the editor's text is replaced: what this tab kept is moved out of the way of what it writes next. */
  setAside: DocumentSaver['setAside'];
  /** Text from elsewhere was chosen over what the editor holds: it is saved on top, as a version of its own. */
  recover: DocumentSaver['recover'];
  /** Where saving stands this moment: for code that waited for a save and must not read the render it began in. */
  now: DocumentSaver['snapshot'];
  /** The article was renamed. */
  retitle: DocumentSaver['retitle'];
  /** Text that was brought back was given up: the article goes back to the one that was opened. */
  discardRecovered: DocumentSaver['discardRecovered'];
}

/**
 * Autosaves one article, and tells the screen where that stands.
 *
 * The timers are the global ones, which a test replaces with fake timers; the
 * requests are `saveDocument` and `openDocument` unless a test sends others.
 */
export function useDocumentSaving(
  userId: string,
  article: ArticleRef,
  opened: SavedCopy,
  dependencies: SaverDependencies = {},
): DocumentSaving {
  const [saver] = useState(() => new DocumentSaver(userId, article, opened, dependencies));
  const view = useSyncExternalStore(saver.subscribe, saver.snapshot);
  useEffect(() => saver.attach(), [saver]);

  const { change, saveNow, retryNow, keepMine, adopt, saveBeforeLeaving, setAside, recover, retitle, discardRecovered, snapshot: now } = saver;
  return { ...view, change, saveNow, retryNow, keepMine, adopt, saveBeforeLeaving, setAside, recover, retitle, discardRecovered, now };
}
