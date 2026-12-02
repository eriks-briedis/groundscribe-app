import { useState, type RefObject } from 'react';

import type { OpenedDocument, StoredDocument } from '@/api/articles';
import type { DocumentJSON, EditorHandle } from '@/editor';

import { savedCopyOf } from './documentSaver';
import { removeBackup, type Backup } from './localBackup';
import type { Recovery } from './openForEditing';
import { sameDocument } from './sameDocument';
import type { DocumentSaving } from './useDocumentSaving';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;
const asStored = (document: DocumentJSON) => document as unknown as StoredDocument;

const newestFirst = (a: Backup, b: Backup) => Date.parse(b.storedAt) - Date.parse(a.storedAt);

/** What the person can do about text this browser kept from earlier visits, and what is left to say about it. */
export function useRecoveredChanges(
  found: Recovery,
  opened: OpenedDocument,
  editor: RefObject<EditorHandle | null>,
  saving: DocumentSaving,
) {
  const [recovery, setRecovery] = useState(found);

  /** Puts a copy in the editor, to be saved on top of the article as it is now. */
  const openCopy = (copy: Backup) => {
    // What the editor holds goes to a copy of its own first, so that choosing a version never costs the text it replaces.
    const aside = saving.setAside();
    // Undoable, so that what was in the editor stays one Undo away.
    editor.current?.setDocument(asDocument(copy.document), { history: 'undoable' });
    const kept = saving.recover(asStored(editor.current?.getDocument() ?? asDocument(copy.document)));
    // Once this tab's own copy holds it, the copy it came from has nothing left to keep.
    if (kept) removeBackup(copy.key);
    const { candidate, older } = recovery;
    // A candidate that was this tab's own copy is the one set aside now.
    const before = candidate.kind !== 'none' && !candidate.backup.own ? [candidate.backup] : [];
    const others = [...before, ...older].filter((other) => other.key !== copy.key);
    // Text that is already kept under another key is not listed twice, nor kept twice.
    const duplicate = aside !== null && others.some((other) => sameDocument(other.document, aside.document));
    if (duplicate) removeBackup(aside.key);
    setRecovery({
      candidate: { kind: 'brought-back', backup: copy },
      older: [...others, ...(aside === null || duplicate ? [] : [aside])].sort(newestFirst),
    });
  };

  /** The person gave the candidate up; the others stay. */
  const discard = async () => {
    const { candidate } = recovery;
    if (candidate.kind === 'none') return;
    if (candidate.kind === 'brought-back') {
      // The editor shows the recovered text, which may have been saved since: this puts the article as it was opened back.
      const back = await saving.discardRecovered(savedCopyOf(opened));
      if (back === null) return;
      editor.current?.setDocument(asDocument(back.document));
    }
    removeBackup(candidate.backup.key);
    setRecovery(({ older }) => ({ candidate: { kind: 'none' }, older }));
  };

  const deleteCopy = (copy: Backup) => {
    removeBackup(copy.key);
    setRecovery(({ candidate, older }) => ({ candidate, older: older.filter((other) => other.key !== copy.key) }));
  };

  /** What was recovered is gone from the editor, replaced by the article as the server has it now. */
  const dismiss = () => setRecovery(({ older }) => ({ candidate: { kind: 'none' }, older }));

  return { recovery, openCopy, discard, deleteCopy, dismiss };
}
