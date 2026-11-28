import { ApiError } from '@/api/client';
import { openDocument, type OpenedDocument, type StoredDocument } from '@/api/projects';

import { forgetProject } from './lastProject';
import { clearBackup, readBackup } from './localBackup';
import { sameDocument } from './sameDocument';

/** What an earlier visit left in this browser for the article that was just opened. */
export type Recovery =
  | { kind: 'none' }
  /** Text edited from the version the server still has. */
  | { kind: 'brought-back'; document: StoredDocument }
  /** Text edited from a version the article has moved on from. */
  | { kind: 'changed-since'; document: StoredDocument; storedAt: string };

const NOTHING: Recovery = { kind: 'none' };

function recoveryFor(opened: OpenedDocument): Recovery {
  const projectId = opened.project.id;
  const backup = readBackup(projectId);
  if (backup === null) return NOTHING;
  if (sameDocument(backup.document, opened.document)) {
    clearBackup(projectId);
    return NOTHING;
  }
  if (backup.baseEtag === opened.etag) return { kind: 'brought-back', document: backup.document };
  return { kind: 'changed-since', document: backup.document, storedAt: backup.storedAt };
}

interface EditorOpening {
  opened: OpenedDocument;
  recovery: Recovery;
}

/** Opens the article and looks for text of its own that this browser kept, before anything is shown. */
export async function openForEditing(projectId: string): Promise<EditorOpening> {
  try {
    const opened = await openDocument(projectId);
    return { opened, recovery: recoveryFor(opened) };
  } catch (failure) {
    // A project that is gone must not be where the next start leads.
    if (failure instanceof ApiError && failure.status === 404) forgetProject(projectId);
    throw failure;
  }
}
