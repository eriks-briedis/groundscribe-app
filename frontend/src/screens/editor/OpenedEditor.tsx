import { useEffect, useRef, useState } from 'react';

import { openDocument, renameProject, type OpenedDocument, type StoredDocument } from '@/api/projects';
import { WorkspaceLayout } from '@/app/layouts';
import { usePageTitle } from '@/app/router';
import { Editor, EditorErrorBoundary, type DocumentJSON, type EditorHandle, type HistoryState } from '@/editor';

import { SourceDropZone } from '../sources/SourceDropZone';
import { useProjectSources } from '../sources/useProjectSources';

import { EvidenceDialog } from './claims/EvidenceDialog';
import { EvidencePanel } from './claims/EvidencePanel';
import { StaleCheckBanner } from './claims/StaleCheckBanner';
import { useProjectClaims } from './claims/useProjectClaims';
import { useWideWindow } from './claims/useWideWindow';
import { savedCopyOf } from './documentSaver';
import { ArticleFrame } from './drafting/ArticleFrame';
import { DraftBanner } from './drafting/DraftBanner';
import { useDraft } from './drafting/useDraft';
import { useEmptyArticle } from './drafting/useEmptyArticle';
import { EditorActions } from './EditorActions';
import { EditorRail } from './EditorRail';
import { rememberProject } from './lastProject';
import type { Recovery } from './openForEditing';
import { ProjectTitle } from './ProjectTitle';
import { RecoveredChanges } from './RecoveredChanges';
import { SaveProblems } from './SaveProblems';
import { useDocumentSaving } from './useDocumentSaving';
import { useRecoveredChanges } from './useRecoveredChanges';

import './claims/claims.css';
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
  /** Whose copies of unsaved text this editor keeps and may bring back. */
  userId: string;
  opened: OpenedDocument;
  /** Text this browser kept from an earlier visit, which has been dealt with by the time the article is shown. */
  recovery: Recovery;
}

/** An article that has been opened: the page around the editor, and everything that keeps it saved. */
export function OpenedEditor({ userId, opened, recovery: found }: OpenedEditorProps) {
  const { project } = opened;
  const editor = useRef<EditorHandle>(null);
  const [history, setHistory] = useState<HistoryState>({ canUndo: false, canRedo: false });
  // The text that was brought back is what the editor starts with; the server's copy stays the saved one.
  const brought = found.candidate.kind === 'brought-back' ? found.candidate.backup.document : undefined;
  const shown = brought ?? opened.document;
  const saving = useDocumentSaving(userId, project.id, savedCopyOf(opened), { recovered: brought });
  const { recovery, openCopy, discard, deleteCopy, dismiss } = useRecoveredChanges(found, opened, editor, saving);

  // The server decides the title, and says it with every answer.
  usePageTitle(saving.title);
  const sources = useProjectSources(project.id);
  const claims = useProjectClaims(project.id, { editor, saving, sources: sources.sources });
  const draft = useDraft(project.id, { editor, saving, claims });
  const article = useEmptyArticle(shown);
  const wide = useWideWindow();
  const { selected } = claims;

  useEffect(() => rememberProject(project.id), [project.id]);
  useSaveShortcut(saving.saveNow);

  const rename = async (next: string) => saving.retitle((await renameProject(project.id, next)).title);

  const loadNewer = async () => {
    const newer = await openDocument(project.id);
    editor.current?.setDocument(asDocument(newer.document));
    saving.adopt(savedCopyOf(newer));
    // The text that was brought back is gone from the editor, so there is nothing left to give up.
    dismiss();
  };

  return (
    <SourceDropZone variant="page" overlayText="Drop to add as sources" onFiles={sources.add}>
      <WorkspaceLayout
        project={{ id: project.id, title: <ProjectTitle title={saving.title} onRename={rename} /> }}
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
        rail={<EditorRail projectId={project.id} claims={claims} sources={sources} />}
        detail={
          wide && selected ? (
            <EvidencePanel projectId={project.id} claim={selected} claims={claims} onClose={() => claims.select(null)} />
          ) : null
        }
      >
        <RecoveredChanges
          candidate={recovery.candidate}
          older={recovery.older}
          onOpen={openCopy}
          onDiscard={discard}
          onDeleteCopy={deleteCopy}
        />
        <SaveProblems saving={saving} onLoadNewer={loadNewer} />
        <DraftBanner draft={draft} projectId={project.id} />
        {claims.notice && !draft.showing ? <StaleCheckBanner notice={claims.notice} onDismiss={claims.dismissNotice} /> : null}
        <ArticleFrame projectId={project.id} saving={saving} empty={article.empty}>
          <EditorErrorBoundary document={asDocument(shown)}>
            <Editor
              ref={editor}
              ariaLabel="Article"
              initialDocument={asDocument(shown)}
              onChange={(document) => {
                saving.change(asStored(document));
                article.observe(asStored(document));
              }}
              onHistoryChange={setHistory}
              claimStates={claims.claimStates}
              selectedClaimId={claims.selectedId}
              onClaimClick={claims.select}
            />
          </EditorErrorBoundary>
        </ArticleFrame>
        {!wide && selected ? (
          <EvidenceDialog projectId={project.id} claim={selected} claims={claims} onClose={() => claims.select(null)} />
        ) : null}
      </WorkspaceLayout>
    </SourceDropZone>
  );
}
