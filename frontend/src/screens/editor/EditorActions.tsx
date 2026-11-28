import { buildPath } from '@/app/router';
import { Button } from '@/ui/Button';
import { IconButton } from '@/ui/IconButton';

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
      <Button href={buildPath('/projects/:projectId/versions', { projectId })} variant="quiet">
        Versions
      </Button>
      <Button href={buildPath('/projects/:projectId/export', { projectId })} variant="primary">
        Export
      </Button>
    </>
  );
}
