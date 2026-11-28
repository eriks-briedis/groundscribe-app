import { useEffect, useRef, useState } from 'react';

import { openDocument, renameProject, type OpenedDocument, type StoredDocument } from '@/api/projects';
import { WorkspaceLayout } from '@/app/layouts';
import { usePageTitle } from '@/app/router';
import { Editor, EditorErrorBoundary, type DocumentJSON, type EditorHandle, type HistoryState } from '@/editor';

import { titleFromDocument } from './documentTitle';
import { EditorActions } from './EditorActions';
import { rememberProject } from './lastProject';
import type { Recovery } from './openForEditing';
import { ProjectTitle } from './ProjectTitle';
import { RecoveredChanges } from './RecoveredChanges';
import { SaveProblems } from './SaveProblems';
import { SourcesRail } from './SourcesRail';
import { useDocumentSaving } from './useDocumentSaving';
import { useRecoveredChanges } from './useRecoveredChanges';

import './editor-screen.css';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;
const asStored = (document: DocumentJSON) => document as unknown as StoredDocument;

/** Ctrl+S or Cmd+S: the browser's own save dialog is no use here. */
function useSaveShortcut(saveNow: () => void) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey) return;
      if (event.key.toLowerCase() !== 's') return;
      event.preventDefault();
      saveNow();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [saveNow]);
}

interface OpenedEditorProps {
  opened: OpenedDocument;
  /** Text this browser kept from an earlier visit, which has been dealt with by the time the article is shown. */
  recovery: Recovery;
}

/** An article that has been opened: the page around the editor, and everything that keeps it saved. */
export function OpenedEditor({ opened, recovery: found }: OpenedEditorProps) {
  const { project } = opened;
  const editor = useRef<EditorHandle>(null);
  const [title, setTitle] = useState(project.title);
  const [renamedByHand, setRenamedByHand] = useState(false);
  const [history, setHistory] = useState<HistoryState>({ canUndo: false, canRedo: false });
  // The text that was brought back is what the editor starts with; the server's copy stays the saved one.
  const shown = found.kind === 'brought-back' ? found.document : opened.document;
  const saving = useDocumentSaving(
    project.id,
    { document: opened.document, etag: opened.etag, revision: opened.revision.ordinal },
    { recovered: found.kind === 'brought-back' ? found.document : undefined },
  );
  const { recovery, openMine, discard } = useRecoveredChanges(found, opened, editor, saving);

  // The server takes an unnamed project's title from the first heading when it saves; this follows it without asking again.
  const saved = saving.savedDocument;
  const shownTitle = renamedByHand || saved === null ? title : titleFromDocument(saved, title);
  usePageTitle(shownTitle);

  useEffect(() => rememberProject(project.id), [project.id]);
  useSaveShortcut(saving.saveNow);

  const rename = async (next: string) => {
    setTitle((await renameProject(project.id, next)).title);
    setRenamedByHand(true);
  };

  const loadNewer = async () => {
    const newer = await openDocument(project.id);
    editor.current?.setDocument(asDocument(newer.document));
    saving.adopt({ document: newer.document, etag: newer.etag, revision: newer.revision.ordinal });
    setTitle(newer.project.title);
  };

  return (
    <WorkspaceLayout
      project={{ id: project.id, title: <ProjectTitle title={shownTitle} onRename={rename} /> }}
      actions={
        <EditorActions
          projectId={project.id}
          saving={saving}
          canUndo={history.canUndo}
          canRedo={history.canRedo}
          onUndo={() => editor.current?.undo()}
          onRedo={() => editor.current?.redo()}
        />
      }
      rail={<SourcesRail />}
    >
      {recovery.kind === 'none' ? null : (
        <RecoveredChanges recovery={recovery} onOpenMine={openMine} onDiscard={discard} />
      )}
      <SaveProblems saving={saving} onLoadNewer={loadNewer} />
      <EditorErrorBoundary document={asDocument(shown)}>
        <Editor
          ref={editor}
          ariaLabel="Article"
          initialDocument={asDocument(shown)}
          onChange={(document) => saving.change(asStored(document))}
          onHistoryChange={setHistory}
        />
      </EditorErrorBoundary>
    </WorkspaceLayout>
  );
}
