import { useState, type RefObject } from 'react';

import type { OpenedDocument, StoredDocument } from '@/api/projects';
import type { DocumentJSON, EditorHandle } from '@/editor';

import type { Recovery } from './openForEditing';
import type { DocumentSaving } from './useDocumentSaving';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;
const asStored = (document: DocumentJSON) => document as unknown as StoredDocument;

/** What the person can do about text this browser kept from an earlier visit, and what is left to say about it. */
export function useRecoveredChanges(
  found: Recovery,
  opened: OpenedDocument,
  editor: RefObject<EditorHandle | null>,
  saving: DocumentSaving,
) {
  const [recovery, setRecovery] = useState(found);

  /** Puts the text from this browser in the editor, to be saved on top of the article as it is now. */
  const openMine = () => {
    if (recovery.kind !== 'changed-since') return;
    // Undoable, so that the article as it is on the server stays one Undo away.
    editor.current?.setDocument(asDocument(recovery.document), { history: 'undoable' });
    saving.recover(asStored(editor.current?.getDocument() ?? asDocument(recovery.document)));
    setRecovery({ kind: 'brought-back', document: recovery.document });
  };

  const discard = () => {
    if (recovery.kind === 'brought-back') {
      editor.current?.setDocument(asDocument(opened.document));
      saving.adopt({ document: opened.document, etag: opened.etag, revision: opened.revision.ordinal });
    } else {
      // The editor already shows the article as it is; only the copy kept in this browser goes.
      saving.discardBackup();
    }
    setRecovery({ kind: 'none' });
  };

  return { recovery, openMine, discard };
}
