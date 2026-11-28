import { buildPath } from '@/app/router';
import { IconButton } from '@/ui/IconButton';

import { LeavingLink } from './LeavingLink';
import { SaveStatus } from './SaveStatus';
import type { DocumentSaving } from './useDocumentSaving';

interface EditorActionsProps {
  projectId: string;
  saving: DocumentSaving;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
}

/** The right-hand side of the header: where saving stands, undo and redo, and the ways on. */
export function EditorActions({ projectId, saving, canUndo, canRedo, onUndo, onRedo }: EditorActionsProps) {
  return (
    <>
      <SaveStatus saving={saving} />
      <IconButton icon="undo" label="Undo" disabled={!canUndo} onClick={onUndo} />
      <IconButton icon="redo" label="Redo" disabled={!canRedo} onClick={onRedo} />
      <LeavingLink to={buildPath('/projects/:projectId/versions', { projectId })} variant="quiet" saving={saving}>
        Versions
      </LeavingLink>
      <LeavingLink to={buildPath('/projects/:projectId/export', { projectId })} variant="primary" saving={saving}>
        Export
      </LeavingLink>
    </>
  );
}
