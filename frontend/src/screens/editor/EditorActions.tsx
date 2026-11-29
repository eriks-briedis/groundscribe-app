import { buildPath } from '@/app/router';
import { Button } from '@/ui/Button';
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
      {/* The rail that holds this is hidden in a narrow window; this is how sources are added there. */}
      <Button href={buildPath('/projects/:projectId/sources', { projectId })} variant="quiet" className="editor-actions__add-sources">
        Add sources
      </Button>
      <LeavingLink to={buildPath('/projects/:projectId/draft', { projectId })} variant="secondary" saving={saving}>
        Draft
      </LeavingLink>
      <LeavingLink to={buildPath('/projects/:projectId/versions', { projectId })} variant="quiet" saving={saving}>
        Versions
      </LeavingLink>
      <LeavingLink to={buildPath('/projects/:projectId/export', { projectId })} variant="primary" saving={saving}>
        Export
      </LeavingLink>
    </>
  );
}
