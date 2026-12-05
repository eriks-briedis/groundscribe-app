import { useCallback, useEffect, useRef, useState } from 'react';

import { openDocument, renameArticle, type OpenedDocument, type StoredDocument } from '@/api/articles';
import { WorkspaceLayout } from '@/app/layouts';
import { navigate, usePageTitle, useRoute } from '@/app/router';
import { Editor, EditorErrorBoundary, type DocumentJSON, type EditorHandle, type HistoryState } from '@/editor';
import { Banner } from '@/ui/Banner';
import { Dialog } from '@/ui/Dialog';
import { useWindowWidth } from '@/ui/useWindowWidth';

import { useArticleHeader } from '../articles/useArticleHeader';
import { useArticleRef } from '../shared/useArticleRef';
import { SourceDropZone } from '../sources/SourceDropZone';
import { useProjectSources } from '../sources/useProjectSources';
import { mayHaveTables } from '../tables/sourcesWithTables';
import { TableFromSourceDialog } from '../tables/TableFromSourceDialog';

import { EvidenceDialog } from './claims/EvidenceDialog';
import { EvidencePanel } from './claims/EvidencePanel';
import { RecheckBar } from './claims/RecheckBar';
import { useArticleClaims, type ArticleClaimsState } from './claims/useArticleClaims';
import { CommentComposer } from './comments/CommentComposer';
import { CommentMargin } from './comments/CommentMargin';
import { CommentsPanel } from './comments/CommentsPanel';
import { useMarginRoom } from './comments/useMarginRoom';
import { useArticleComments } from './comments/useArticleComments';
import { RevisionBanner } from './revision/RevisionBanner';
import { RevisionReview } from './revision/RevisionReview';
import { reviewMenuItems } from './review/reviewMenu';
import { ReviewPanel } from './review/ReviewPanel';
import { StartReviewDialog } from './review/StartReviewDialog';
import { useArticleReview } from './review/useArticleReview';
import { useReviewRun } from './review/useReviewRun';
import { LinkedTables } from './tables/LinkedTables';
import { sourceAddress } from './tables/sourceAddress';
import { UpdateTableDialog } from './tables/UpdateTableDialog';
import { useArticleTables } from './tables/useArticleTables';
import { useTableUpdate } from './tables/useTableUpdate';
import { ArticleTitle } from './ArticleTitle';
import { savedCopyOf } from './documentSaver';
import { ArticleFrame } from './drafting/ArticleFrame';
import { DraftBanner } from './drafting/DraftBanner';
import { useDraft } from './drafting/useDraft';
import { useEmptyArticle } from './drafting/useEmptyArticle';
import { EditorActions, EditorCompactActions } from './EditorActions';
import { EditorRail } from './EditorRail';
import { leaveTo } from './LeavingLink';
import { rememberArticle } from './lastArticle';
import type { Recovery } from './openForEditing';
import { PhoneSheets } from './PhoneSheets';
import { RecoveredChanges } from './RecoveredChanges';
import { SaveProblems } from './SaveProblems';
import { SidePanel, type SideTab } from './SidePanel';
import { useDocumentSaving } from './useDocumentSaving';
import { usePhoneMenu } from './usePhoneMenu';
import { RAIL_COLLAPSED_KEY, SIDE_PANEL_COLLAPSED_KEY, useRailCollapsed } from './useRailCollapsed';
import { useRecoveredChanges } from './useRecoveredChanges';
import { useSidePanel } from './useSidePanel';

import './claims/claims.css';
import './revision/revision.css';
import './review/review.css';
import './comments/comments.css';
import './editor-screen.css';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;
const asStored = (document: DocumentJSON) => document as unknown as StoredDocument;

const EVIDENCE_HINT =
  'Select a claim in the article or in the list to see its evidence. From the keyboard, F8 moves to the next marked sentence or comment, Shift+F8 to the one before, and Alt+Enter opens the one at the cursor.';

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
  const article = useArticleRef(opened.article.project_id, opened.article.id);
  const editor = useRef<EditorHandle>(null);
  const [history, setHistory] = useState<HistoryState>({ canUndo: false, canRedo: false, undoDepth: 0 });
  // The text that was brought back is what the editor starts with; the server's copy stays the saved one.
  const brought = found.candidate.kind === 'brought-back' ? found.candidate.backup.document : undefined;
  const shown = brought ?? opened.document;
  const saving = useDocumentSaving(userId, article, savedCopyOf(opened), { recovered: brought });
  const { recovery, openCopy, discard, deleteCopy, dismiss } = useRecoveredChanges(found, opened, editor, saving);

  // The server decides the title, and says it with every answer.
  usePageTitle(saving.title);
  const sources = useProjectSources(article.projectId);
  const claims = useArticleClaims(article, { editor, saving, sources: sources.sources });
  const tables = useArticleTables(article, { saving, sources });
  const updatingTable = useTableUpdate(article, editor, tables);
  const [choosingTable, setChoosingTable] = useState(false);
  const { pathname, search } = useRoute();
  const draft = useDraft(article, { editor, saving, claims });
  const blank = useEmptyArticle(shown);
  const width = useWindowWidth();
  const wide = width === 'wide';
  const rail = useRailCollapsed(RAIL_COLLAPSED_KEY);
  const side = useRailCollapsed(SIDE_PANEL_COLLAPSED_KEY);
  const { selected } = claims;
  const panel = useSidePanel(selected?.id ?? null);
  const { showComments } = panel;
  // A writer who folded the panel is writing undisturbed: the caret, or a claim chosen in the article, leaves it folded, and only asking for what it holds opens it.
  // Where it is not a column, the stored choice is left alone.
  const unfoldSide = () => {
    if (wide && side.collapsed) side.expand();
  };
  const openSideOn = (tab: SideTab) => {
    panel.setTab(tab);
    side.expand();
  };
  // Choosing a state in the left panel asks for the evidence of the next claim in it.
  const railClaims: ArticleClaimsState = {
    ...claims,
    jumpTo: (status) => {
      claims.jumpTo(status);
      unfoldSide();
    },
  };
  // Comments and evidence share the column; asking for one puts the other away.
  const showPanel = () => {
    claims.select(null);
    showComments();
  };
  // The comments stand beside the article where the work area has room for them, and are written at the selection on any wide window.
  const frame = useRef<HTMLDivElement>(null);
  const room = useMarginRoom(frame);
  const margin = wide && room;
  const reviewRun = useReviewRun({ article, saving, onNoConnection: claims.markConnectionMissing });
  const comments = useArticleComments(article, {
    editor,
    saving,
    claims,
    showPanel,
    placement: { margin, anchoredComposer: wide },
    drafting: draft.running,
    reviewing: reviewRun.running,
    undoDepth: history.undoDepth,
  });
  // Asking for the review, or starting it, brings its panel up: the writer wants to see it read.
  const showReviewPanel = () => {
    claims.select(null);
    // Where the review is a column the tab is enough; a dialog that is set while it is not would come up when the window narrows.
    if (wide) panel.setTab('review');
    else panel.showReview();
    unfoldSide();
  };
  const review = useArticleReview({ article, editor, saving, run: reviewRun, comments, drafting: draft.running, empty: blank.empty, showPanel: showReviewPanel });
  const phoneMenu = usePhoneMenu({ commentCount: comments.total, showComments: showPanel, selectedClaimId: claims.selectedId });
  const [evidenceTakesFocus, setEvidenceTakesFocus] = useState(false);
  const stopTakingFocus = useCallback(() => setEvidenceTakesFocus(false), []);
  // Closing the panel from the keyboard must not strand the focus on something that is gone: it goes back to the claim.
  const closeEvidence = () => {
    const id = selected?.id;
    claims.select(null);
    if (!(id !== undefined && editor.current?.focusAnnotation('claim', id))) editor.current?.focus();
  };
  // Alt+Enter in the article opens the card of the claim or comment at the caret, and the keyboard follows it there.
  const openedByKeyboard = (kind: 'claim' | 'comment', id: string) => {
    if (!wide) return;
    if (kind === 'claim') setEvidenceTakesFocus(true);
    else comments.commentOpened(id);
    // The card of a comment that stands beside the text is not in the panel.
    if (kind === 'claim' || !margin) unfoldSide();
  };

  useEffect(() => rememberArticle(article), [article]);

  // A table put in the article from the Sources screen: the editor opens at it, and the address is left as any other.
  useEffect(() => {
    const tableId = new URLSearchParams(search).get('table');
    if (tableId === null) return;
    editor.current?.scrollToTable(tableId);
    navigate(pathname, { replace: true });
  }, [pathname, search]);
  useSaveShortcut(saving.saveNow);

  const rename = async (next: string) => saving.retitle((await renameArticle(article, next)).title);
  const header = useArticleHeader(article, 'editor', <ArticleTitle title={saving.title} onRename={rename} />, (to) => leaveTo(to, saving), saving.title);

  const loadNewer = async () => {
    const newer = await openDocument(article);
    editor.current?.setDocument(asDocument(newer.document));
    saving.adopt(savedCopyOf(newer));
    // The text that was brought back is gone from the editor, so there is nothing left to give up.
    dismiss();
  };

  return (
    <SourceDropZone variant="page" overlayText="Drop to add as sources" onFiles={sources.add}>
      <WorkspaceLayout
        project={header}
        actions={
          wide ? (
            <EditorActions
              article={article}
              saving={saving}
              canUndo={history.canUndo}
              canRedo={history.canRedo}
              onUndo={() => editor.current?.undo()}
              onRedo={() => editor.current?.redo()}
              unapplied={comments.toReview.length}
              revising={comments.revision.run.running}
              reviewing={reviewRun.running}
              review={{ blocked: review.blocked, onOpen: review.openForm }}
            />
          ) : undefined
        }
        compact={
          <EditorCompactActions
            saving={saving}
            unapplied={comments.toReview.length}
            comments={width === 'narrow' ? { count: comments.total, onOpen: showPanel } : undefined}
          />
        }
        menuItems={wide ? undefined : [...(width === 'phone' ? phoneMenu.items : []), ...reviewMenuItems(review, showReviewPanel)]}
        goTo={(to) => leaveTo(to, saving)}
        railFolded={rail.collapsed}
        rail={<EditorRail article={article} claims={railClaims} sources={sources} collapse={rail} />}
        detail={
          wide ? (
            <SidePanel
              tab={panel.tab}
              onTab={panel.setTab}
              commentCount={comments.total}
              reviewCount={review.waiting}
              evidence={
                selected ? (
                  <EvidencePanel
                    article={article}
                    claim={selected}
                    claims={claims}
                    onClose={closeEvidence}
                    takeFocus={evidenceTakesFocus}
                    onFocused={stopTakingFocus}
                  />
                ) : (
                  <p className="muted side-panel__hint">{EVIDENCE_HINT}</p>
                )
              }
              tables={<LinkedTables links={tables.links} onShow={(tableId) => editor.current?.scrollToTable(tableId)} onUpdate={(tableId) => void updatingTable.start(tableId)} />}
              comments={<CommentsPanel comments={comments} returnsToArticle />}
              review={<ReviewPanel review={review} returnsToArticle />}
              collapse={side}
              onOpen={openSideOn}
            />
          ) : null
        }
      >
        {/* The page's heading is the article's name; the article's own headings are inside the text box. */}
        <h1 className="visually-hidden">{saving.title}</h1>
        <RecoveredChanges
          candidate={recovery.candidate}
          older={recovery.older}
          onOpen={openCopy}
          onDiscard={discard}
          onKeep={dismiss}
          onDeleteCopy={deleteCopy}
        />
        <SaveProblems saving={saving} onLoadNewer={loadNewer} />
        {updatingTable.problem === null ? null : (
          <Banner tone="error" onDismiss={updatingTable.dismissProblem}>
            {updatingTable.problem}
          </Banner>
        )}
        <DraftBanner draft={draft} article={article} saving={saving} />
        <RevisionBanner revision={comments.revision} article={article} saving={saving} />
        <ArticleFrame ref={frame} article={article} saving={saving} empty={blank.empty}>
          <EditorErrorBoundary document={asDocument(shown)}>
            <Editor
              ref={editor}
              ariaLabel="Article"
              initialDocument={asDocument(shown)}
              onChange={(document) => {
                saving.change(asStored(document));
                blank.observe(asStored(document));
                comments.documentChanged(document);
              }}
              onHistoryChange={setHistory}
              withHistory={!wide}
              claimStates={claims.claimStates}
              selectedClaimId={claims.selectedId}
              onClaimClick={claims.select}
              comments={comments.forEditor.comments}
              selectedCommentId={comments.forEditor.selectedCommentId}
              onCommentClick={comments.commentClicked}
              onAnnotationOpen={openedByKeyboard}
              onRequestComment={comments.requestComment}
              floatingComment={width === 'phone' ? 'edge' : 'above'}
              composer={wide && comments.composer.text !== null ? <CommentComposer composer={comments.composer} /> : undefined}
              margin={margin ? (positions) => <CommentMargin comments={comments} positions={positions} /> : undefined}
              tables={tables.presentation}
              sourceHref={(origin) => sourceAddress(article.projectId, sources.sources, origin)}
              onTableSource={(origin) => leaveTo(sourceAddress(article.projectId, sources.sources, origin), saving)}
              onTableUpdate={(tableId) => void updatingTable.start(tableId)}
              onRequestSourceTable={() => setChoosingTable(true)}
              proposals={comments.forEditor.proposals}
              onProposalChoice={(proposalId, choice) => void comments.decisions.choose(proposalId, choice)}
              onProposalsUnplaced={comments.unplacedChanged}
            />
          </EditorErrorBoundary>
        </ArticleFrame>
        {draft.showing ? null : <RecheckBar claims={claims} />}
        {!wide && selected ? (
          <EvidenceDialog article={article} claim={selected} claims={claims} onClose={() => claims.select(null)} />
        ) : null}
        {!wide && panel.commentsOpen ? (
          <Dialog open onClose={panel.closeComments} title="Comments" width={520} closeButton>
            <CommentsPanel comments={comments} />
          </Dialog>
        ) : null}
        {!wide && panel.reviewOpen ? (
          <Dialog open onClose={panel.closeReview} title="Review" width={520} closeButton>
            <ReviewPanel review={review} />
          </Dialog>
        ) : null}
        {review.formOpen ? <StartReviewDialog review={review} /> : null}
        {choosingTable ? (
          <TableFromSourceDialog
            projectId={article.projectId}
            sources={sources.sources.filter(mayHaveTables)}
            onInsert={async (table) => editor.current?.insertTable(table)}
            onClose={() => {
              setChoosingTable(false);
              editor.current?.focus();
            }}
          />
        ) : null}
        <UpdateTableDialog updating={updatingTable} />
        {comments.revision.decisions.reviewing && comments.revision.ready ? <RevisionReview waiting={comments.revision.ready} comments={comments} editor={editor} /> : null}
        {width === 'phone' ? <PhoneSheets menu={phoneMenu} article={article} claims={claims} sources={sources} /> : null}
      </WorkspaceLayout>
    </SourceDropZone>
  );
}
