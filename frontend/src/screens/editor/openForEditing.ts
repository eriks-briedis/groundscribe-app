import { ApiError } from '@/api/client';
import { openDocument, type OpenedDocument } from '@/api/projects';

import { forgetProject } from './lastProject';
import { holdOwnBackup, listBackups, removeBackup, type Backup } from './localBackup';
import { sameDocument } from './sameDocument';

/** What the newest copy this browser kept for the article that was just opened means for the editor. */
export type Candidate =
  | { kind: 'none' }
  /** Text edited from the version the server still has: the editor starts with it. */
  | { kind: 'brought-back'; backup: Backup }
  /** Text edited from a version the article has moved on from: offered, not loaded. */
  | { kind: 'changed-since'; backup: Backup };

/** What earlier visits left in this browser: the newest copy, and every other one that is still kept. */
export interface Recovery {
  candidate: Candidate;
  /** The other copies, newest first, from any tab. */
  older: Backup[];
}

const NOTHING: Recovery = { candidate: { kind: 'none' }, older: [] };

function recoveryFor(userId: string, opened: OpenedDocument): Recovery {
  const projectId = opened.project.id;
  // A copy that says what the article says holds nothing to recover.
  const copies = listBackups(userId, projectId).filter((copy) => {
    if (!sameDocument(copy.document, opened.document)) return true;
    removeBackup(copy.key);
    return false;
  });
  const [newest, ...rest] = copies;
  if (newest === undefined) return NOTHING;

  // This tab types into its own copy as soon as the editor is there: one that is not in the editor is moved aside first.
  const aside = (copy: Backup) => (copy.own ? (holdOwnBackup(userId, projectId) ?? copy) : copy);
  if (newest.baseEtag === opened.etag) {
    return { candidate: { kind: 'brought-back', backup: newest }, older: rest.map(aside) };
  }
  return { candidate: { kind: 'changed-since', backup: aside(newest) }, older: rest.map(aside) };
}

interface EditorOpening {
  opened: OpenedDocument;
  recovery: Recovery;
}

/** Opens the article and looks for text of the person's own that this browser kept, before anything is shown. */
export async function openForEditing(userId: string, projectId: string): Promise<EditorOpening> {
  try {
    const opened = await openDocument(projectId);
    return { opened, recovery: recoveryFor(userId, opened) };
  } catch (failure) {
    // A project that is gone must not be where the next start leads.
    if (failure instanceof ApiError && failure.status === 404) forgetProject(projectId);
    throw failure;
  }
}
