/**
 * The article editor: toolbar, sheet and prose.
 *
 * The component is uncontrolled. It starts from `initialDocument`, reports
 * every change through `onChange`, and is driven from outside through its
 * ref (`EditorHandle`). Nothing here reaches the network.
 */
import { undoDepth } from '@tiptap/pm/history';
import type { EditorState, Transaction } from '@tiptap/pm/state';
import type { EditorView } from '@tiptap/pm/view';
import { EditorContent, useEditor, type Editor as TiptapEditor } from '@tiptap/react';
import { useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode, type Ref } from 'react';

import { ensureBlockIds } from './blockIds';
import { documentFromJSON, documentToJSON } from './schema/schema';

import type { Anchor } from './anchors';
import {
  addComment,
  addCommentAt,
  appendDocument,
  applyClaims,
  applyRevision,
  focusAfterSelection,
  focusAnnotation,
  getSelection,
  removeAnnotation,
  replaceAnchor,
  replaceComment,
  replaceProposal,
  scrollToAnnotation,
  scrollToProposal,
  setDocument,
  showPassage,
  type ApplyClaimsResult,
  type ApplyRevisionResult,
  type ClaimPlacement,
  type CommentScope,
  type EditorSelection,
  type ReplaceOptions,
  type ReplaceResult,
  type SetDocumentOptions,
} from './commands';
import { editorExtensions } from './extensions';
import { presentAnnotations, type AnnotationPresentation } from './plugins/annotationView';
import { adoptBrowserSelection } from './plugins/browserSelection';
import { presentProposals } from './plugins/proposalView';
import { presentTables } from './plugins/tableView';
import type { TableOrigin } from './schema/table';
import { insertTable, planTableUpdate, scrollToTable, updateTable, type FreshTable, type TableUpdate } from './tableCommands';
import { SelectionComment, type CommentPlacement } from './SelectionComment';
import { EditorToolbar } from './toolbar/EditorToolbar';
import { useCommentPositions, type CommentPositions } from './useCommentPositions';
import type { AnnotationKind, DocumentJSON, EditorClaimState, EditorComment, EditorEdit, EditorProposal, EditorTablePresentation, NodeJSON, ProposalChoice } from './types';

import './editor.css';

export interface HistoryState {
  canUndo: boolean;
  canRedo: boolean;
  /** How many steps can be undone. A page that offers to undo one change knows by it whether something was done since. */
  undoDepth: number;
}

export interface EditorHandle {
  undo(): void;
  redo(): void;
  canUndo(): boolean;
  canRedo(): boolean;
  focus(): void;
  /** Puts the caret after the selected text and focuses the editor. */
  focusAfterSelection(): void;
  /** How many steps can be undone now. */
  undoDepth(): number;
  getDocument(): DocumentJSON;
  setDocument(doc: DocumentJSON, options?: SetDocumentOptions): void;
  /** Adds the document's blocks after the last one, as one undoable step. */
  appendDocument(doc: DocumentJSON): void;
  /** Replaces the article by a revised one as one undoable step; blocks that read the same stay the article's own. */
  applyRevision(revised: DocumentJSON): ApplyRevisionResult;
  getSelection(): EditorSelection;
  /** Marks the current selection as the text of a comment. False when nothing is selected. */
  addComment(commentId: string): boolean;
  /** Marks the passage the anchor quotes as the text of a comment. The marked text, or `null` when the article no longer has it. */
  addCommentAt(commentId: string, anchor: Anchor): string | null;
  /** Draws the passage the anchor quotes for a moment, and scrolls to it. False when the article no longer has it. */
  showPassage(anchor: Anchor): boolean;
  /** Removes an annotation from all of its text. False when it was not in the document. */
  removeAnnotation(kind: AnnotationKind, id: string): boolean;
  applyClaims(placements: readonly ClaimPlacement[]): ApplyClaimsResult;
  replaceAnchor(anchor: Anchor, markdown: string, options?: ReplaceOptions): ReplaceResult;
  /** Places an offered edit in the article as one undoable step, if its text is still there. */
  replaceProposal(edit: EditorEdit): ReplaceResult;
  /** Replaces what a comment's mark covers, if that is still `expected`: takes an accepted edit back. */
  replaceComment(commentId: string, markdown: string, scope: CommentScope, expected: string): ReplaceResult;
  /** False when the annotation is not in the document. */
  scrollToAnnotation(kind: AnnotationKind, id: string): boolean;
  /** Puts the caret at the start of the annotation's text and focuses the editor. False when the annotation is not in the document. */
  focusAnnotation(kind: AnnotationKind, id: string): boolean;
  /** False when the proposal is not drawn. */
  scrollToProposal(proposalId: string): boolean;
  /** Puts the table after the block the caret is in, as one undoable step, with the caret in its first cell. */
  insertTable(table: NodeJSON): void;
  /** Brings a table into view with the caret in its first cell. False when the article has no such table. */
  scrollToTable(tableId: string): boolean;
  /** What taking the source's values into a table would change, or `null` when the article has no such table with a link. */
  planTableUpdate(tableId: string, fresh: FreshTable): TableUpdate | null;
  /** Puts the source's values into the cells that differ, as one undoable step. False when the article has no such table with a link. */
  updateTable(tableId: string, fresh: FreshTable): boolean;
}

export interface EditorProps {
  ref?: Ref<EditorHandle>;
  /** Read once, when the editor is created. Use `setDocument` to load another. */
  initialDocument?: DocumentJSON;
  /** Called on every change to the document. The caller debounces saving. */
  onChange?: (doc: DocumentJSON) => void;
  onSelectionChange?: (selection: EditorSelection) => void;
  onHistoryChange?: (history: HistoryState) => void;
  /** State by claim id. A claim without an entry is shown as unchecked. */
  claimStates?: Readonly<Record<string, EditorClaimState>>;
  selectedClaimId?: string | null;
  /** The comments to show. A comment mark whose id is not listed is not drawn. */
  comments?: readonly EditorComment[];
  /** The comment whose text is highlighted. */
  selectedCommentId?: string | null;
  /** The edits on offer, drawn in the article. A proposal that does not resolve there is reported, not drawn. */
  proposals?: readonly EditorProposal[];
  onProposalChoice?: (proposalId: string, choice: ProposalChoice) => void;
  onProposalsUnplaced?: (proposalIds: string[]) => void;
  onClaimClick?: (claimId: string) => void;
  onCommentClick?: (commentId: string) => void;
  /** Alt+Enter opened the card of the claim or comment at the caret; `onClaimClick` or `onCommentClick` was called for it first. */
  onAnnotationOpen?: (kind: AnnotationKind, id: string) => void;
  /**
   * The author asked to comment on the selection (toolbar button or Mod-Alt-M).
   * Without it the editor offers neither; whether it is given is read once, when the editor is created.
   */
  onRequestComment?: () => void;
  /**
   * A small button comes up beside selected text, to ask for a comment on it; this is where it floats when there is no
   * margin to put it in. Needs `onRequestComment`. Without it there is no such button.
   */
  floatingComment?: Exclude<CommentPlacement, 'beside'>;
  /** The box a comment is written in, shown at the selection while there is one. */
  composer?: ReactNode;
  /** How the tables made from sources stand. Without it they show no line about their source. */
  tables?: EditorTablePresentation;
  /** The address of the source a table was copied from, for the line under the table. */
  sourceHref?: (origin: TableOrigin) => string;
  /** The line under a table was followed to its source. */
  onTableSource?: (origin: TableOrigin) => void;
  /** "Update from source" was pressed under a table. */
  onTableUpdate?: (tableId: string) => void;
  /**
   * "From a source…" was chosen in the toolbar's Table menu.
   * Without it the menu offers an empty table only; whether it is given is read once, when the editor is created.
   */
  onRequestSourceTable?: () => void;
  /**
   * A column beside the sheet, for what is level with the text it is about. It is given where each comment's
   * text starts, as an offset from the column's own top. Without it there is no column, and the comment button
   * floats above the selection instead of beside the sheet.
   */
  margin?: (positions: CommentPositions) => ReactNode;
  /** Undo and redo lead the toolbar, for a page whose header has no room for them. */
  withHistory?: boolean;
  readOnly?: boolean;
  ariaLabel: string;
}

const NO_CLAIM_STATES: Readonly<Record<string, EditorClaimState>> = {};
const NO_COMMENTS: readonly EditorComment[] = [];
const NO_PROPOSALS: readonly EditorProposal[] = [];
const NO_TABLES: EditorTablePresentation = { sources: null, links: {} };

function contentAttributes(ariaLabel: string, readOnly: boolean): Record<string, string> {
  return {
    class: 'prose editor__content',
    role: 'textbox',
    'aria-multiline': 'true',
    'aria-label': ariaLabel,
    'aria-readonly': String(readOnly),
    // Step through the marked sentences and comments, and open the one at the caret.
    'aria-keyshortcuts': 'F8 Shift+F8 Alt+Enter',
  };
}

/** A ref that always holds the latest props, for callbacks created once. */
function useLatest<Value>(value: Value) {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  });
  return ref;
}

/** Dispatches what the page decided, not the writer, after the editor has taken the selection the browser holds. */
function dispatchFromOutside(view: EditorView, build: (state: EditorState) => Transaction): void {
  adoptBrowserSelection(view);
  view.dispatch(build(view.state));
}

/** A command the page gives the editor on its own account: it must not undo a selection the writer has just made. */
function fromOutside<Args extends unknown[], Result>(editor: TiptapEditor, command: (editor: TiptapEditor, ...args: Args) => Result) {
  return (...args: Args): Result => {
    adoptBrowserSelection(editor.view);
    return command(editor, ...args);
  };
}

export function Editor(props: EditorProps) {
  const {
    ref,
    initialDocument,
    claimStates = NO_CLAIM_STATES,
    selectedClaimId = null,
    comments = NO_COMMENTS,
    selectedCommentId = null,
    proposals = NO_PROPOSALS,
    tables = NO_TABLES,
    readOnly = false,
    withHistory = false,
    floatingComment,
    composer,
    margin,
    ariaLabel,
  } = props;
  const latest = useLatest(props);
  const [commentable] = useState(() => props.onRequestComment !== undefined);
  const [tableFromSource] = useState(() => props.onRequestSourceTable !== undefined);
  const [linkOpen, setLinkOpen] = useState(false);
  // Validated and given block ids once; an invalid document throws rather than load in part.
  const [content] = useState(() => (initialDocument ? documentToJSON(ensureBlockIds(documentFromJSON(initialDocument))) : undefined));
  const page = useRef<HTMLDivElement>(null);
  const history = useRef<HistoryState>({ canUndo: false, canRedo: false, undoDepth: 0 });

  const presentation = useMemo<AnnotationPresentation>(
    () => ({ claimStates, selectedClaimId, selectedCommentId, comments }),
    [claimStates, selectedClaimId, selectedCommentId, comments],
  );

  const editor = useEditor({
    extensions: editorExtensions({
      initial: presentation,
      onClaimClick: (claimId) => latest.current.onClaimClick?.(claimId),
      onCommentClick: (commentId) => latest.current.onCommentClick?.(commentId),
      onAnnotationOpen: (kind, id) => latest.current.onAnnotationOpen?.(kind, id),
      onRequestLink: () => setLinkOpen(true),
      onRequestComment: commentable ? () => latest.current.onRequestComment?.() : undefined,
      onProposalChoice: (proposalId, choice) => latest.current.onProposalChoice?.(proposalId, choice),
      onProposalsUnplaced: (proposalIds) => latest.current.onProposalsUnplaced?.(proposalIds),
      initialTables: tables,
      sourceHref: (origin) => latest.current.sourceHref?.(origin) ?? '',
      onTableSource: (origin) => latest.current.onTableSource?.(origin),
      onTableUpdate: (tableId) => latest.current.onTableUpdate?.(tableId),
    }),
    content,
    editable: !readOnly,
    editorProps: { attributes: contentAttributes(ariaLabel, readOnly) },
    shouldRerenderOnTransaction: false,
    onUpdate: ({ editor: updated }) => latest.current.onChange?.(updated.getJSON() as DocumentJSON),
    onTransaction: ({ editor: current, transaction }) => {
      if (transaction.docChanged || transaction.selectionSet) latest.current.onSelectionChange?.(getSelection(current));
      const next = { canUndo: current.can().undo(), canRedo: current.can().redo(), undoDepth: undoDepth(current.state) };
      if (next.canUndo === history.current.canUndo && next.canRedo === history.current.canRedo && next.undoDepth === history.current.undoDepth) return;
      history.current = next;
      latest.current.onHistoryChange?.(next);
    },
  });

  useEffect(() => {
    editor.setOptions({ editable: !readOnly, editorProps: { attributes: contentAttributes(ariaLabel, readOnly) } });
  }, [editor, readOnly, ariaLabel]);

  // What is drawn comes from outside the writer's hands, and may arrive while the browser's selection has not reached the editor.
  useEffect(() => {
    dispatchFromOutside(editor.view, (state) => presentAnnotations(state, presentation));
  }, [editor, presentation]);

  useEffect(() => {
    dispatchFromOutside(editor.view, (state) => presentProposals(state.tr, proposals));
  }, [editor, proposals]);

  useEffect(() => {
    dispatchFromOutside(editor.view, (state) => presentTables(state, tables));
  }, [editor, tables]);

  const positions = useCommentPositions(editor, page, margin !== undefined);

  useImperativeHandle(
    ref,
    () => ({
      undo: () => editor.commands.undo(),
      redo: () => editor.commands.redo(),
      canUndo: () => editor.can().undo(),
      canRedo: () => editor.can().redo(),
      focus: () => editor.commands.focus(),
      focusAfterSelection: () => focusAfterSelection(editor),
      undoDepth: () => undoDepth(editor.state),
      getDocument: () => editor.getJSON() as DocumentJSON,
      setDocument: (doc, options) => setDocument(editor, doc, options),
      appendDocument: fromOutside(editor, appendDocument),
      applyRevision: fromOutside(editor, applyRevision),
      getSelection: () => getSelection(editor),
      addComment: (commentId) => addComment(editor, commentId),
      addCommentAt: fromOutside(editor, addCommentAt),
      showPassage: (anchor) => showPassage(editor, anchor),
      removeAnnotation: fromOutside(editor, removeAnnotation),
      applyClaims: fromOutside(editor, applyClaims),
      replaceAnchor: fromOutside(editor, replaceAnchor),
      replaceProposal: fromOutside(editor, replaceProposal),
      replaceComment: fromOutside(editor, replaceComment),
      scrollToAnnotation: (kind, id) => scrollToAnnotation(editor, kind, id),
      focusAnnotation: (kind, id) => focusAnnotation(editor, kind, id),
      scrollToProposal: (proposalId) => scrollToProposal(editor, proposalId),
      insertTable: fromOutside(editor, insertTable),
      scrollToTable: (tableId) => scrollToTable(editor, tableId),
      planTableUpdate: (tableId, fresh) => planTableUpdate(editor, tableId, fresh),
      updateTable: fromOutside(editor, updateTable),
    }),
    [editor],
  );

  return (
    <div className="editor">
      {readOnly ? null : (
        <EditorToolbar
          editor={editor}
          linkOpen={linkOpen}
          onLinkOpenChange={setLinkOpen}
          onRequestComment={commentable ? () => latest.current.onRequestComment?.() : undefined}
          onRequestSourceTable={tableFromSource ? () => latest.current.onRequestSourceTable?.() : undefined}
          withHistory={withHistory}
        />
      )}
      <div className="editor__canvas">
        <div ref={page} className="editor__page">
          <article className="prose-sheet editor__sheet">
            <EditorContent editor={editor} />
          </article>
          {margin ? (
            <section className="editor__margin" aria-label="Comments beside the text">
              {margin(positions)}
              <SelectionComment editor={editor} placement="beside" onRequest={floatingComment && commentable ? () => latest.current.onRequestComment?.() : undefined} composer={composer} />
            </section>
          ) : (
            <SelectionComment editor={editor} placement={floatingComment ?? 'above'} onRequest={floatingComment && commentable ? () => latest.current.onRequestComment?.() : undefined} composer={composer} />
          )}
        </div>
      </div>
    </div>
  );
}
