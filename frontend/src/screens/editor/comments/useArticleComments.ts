/**
 * The comments of an article: read from the server, shown in the editor and in the panel, fixed on request, and their proposed edits decided.
 *
 * The article is only ever changed by the writer's own hand, or by an edit
 * the writer accepted; the model's edits are drawn where they would go and
 * wait.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import type { CommentOut, LastEditRun, EditProposalOut } from '@/api/comments';
import type { DocumentJSON, EditorComment, EditorHandle, EditorProposal } from '@/editor';

import { useAction } from '../claims/useAction';
import type { ArticleClaimsState } from '../claims/useArticleClaims';
import { useArticleRevision, type ArticleRevision } from '../revision/useArticleRevision';
import { useCheckpoint } from '../useCheckpoint';
import type { DocumentSaving } from '../useDocumentSaving';

import { appliedInLastRun, buildCards, numberComments, outsideSuggestions, proposalsToReview, selectionComments, type CommentCard, type ProposalView } from './cards';
import { commentsInDocumentOrder } from './commentOrder';
import { editorProposal } from './proposalTargets';
import { useCheckAfterReview } from './useCheckAfterReview';
import { useCommentActions, type CommentActions } from './useCommentActions';
import { useCommentList } from './useCommentList';
import { useComposer, type Composer } from './useComposer';
import { useFixing, type Fixing } from './useFixing';
import { useNotes, type Notes } from './useNotes';
import { useProposalDecisions, type ProposalDecisions } from './useProposalDecisions';

export interface ArticleComments {
  loaded: boolean;
  /** The first read of the list did not work; `reload` tries again. */
  loadFailed: boolean;
  reload: () => void;
  article: ArticleRef;
  /** The article's saving, for links that leave the editor and wait for it. */
  saving: DocumentSaving;
  connection: ArticleClaimsState['connection'];
  composer: Composer;
  cards: readonly CommentCard[];
  /** The notes on the whole article. */
  notes: Notes;
  /** The comments and the notes together. */
  total: number;
  /** Notes on the whole article are answered by one revision, which is run, reviewed and used from here. */
  revision: ArticleRevision;
  /** The editor is reading the article, so edits and revisions wait for it. */
  reviewing: boolean;
  /** Comments on passages are shown in a column beside the article, level with their text. */
  inMargin: boolean;
  /** A comment is written in a box at the selection, not in the panel. */
  anchoredComposer: boolean;
  /** The edits waiting for a decision, within the writer's selections. */
  toReview: readonly EditProposalOut[];
  /** The model's suggestions outside every selection. */
  outside: readonly EditProposalOut[];
  /** The edits of the latest run that are in the article. */
  undoable: readonly EditProposalOut[];
  fixing: Fixing;
  /** How the newest finished run went. */
  lastRun: LastEditRun | null;
  /** The name of the action that is under way, or `null`. */
  busy: string | null;
  /** The sentence for the last action that failed. */
  problem: string | null;
  /** The comments the writer ticked, which can be fixed. */
  checked: ReadonlySet<string>;
  /** Those that await a fix. */
  pendingIds: readonly string[];
  toggleChecked: (commentId: string) => void;
  /** The card whose text is highlighted in the article. */
  selectedId: string | null;
  /** The comment's card was chosen: its text is shown in the article. */
  showInArticle: (card: CommentCard) => void;
  showSuggestion: (proposal: EditProposalOut) => void;
  edit: CommentActions['edit'];
  remove: CommentActions['remove'];
  decisions: ProposalDecisions;
  /** Writes edits for the ticked comments that are still waiting. */
  fixSelected: () => Promise<void>;
  /** Rejects the edit and writes another for the same comment. */
  retry: (card: CommentCard) => Promise<void>;
  /** What the editor needs to draw. */
  forEditor: {
    comments: readonly EditorComment[];
    proposals: readonly EditorProposal[];
    selectedCommentId: string | null;
  };
  /** The editor reports a change to the article. */
  documentChanged: (document: DocumentJSON) => void;
  /** The editor reports which of the proposals on offer it cannot place in the article as it is now. */
  unplacedChanged: (proposalIds: readonly string[]) => void;
  /** The comment's text was clicked in the article. */
  commentClicked: (commentId: string) => void;
  /** The writer opened the comment's card from the keyboard: its card takes the focus. */
  commentOpened: (commentId: string) => void;
  /** The card that is to take the focus once it is drawn, until it has. */
  focusCardId: string | null;
  cardFocused: () => void;
  /** Escape in the panel: focus goes back to the article, to the selected comment's text when there is one. */
  returnToArticle: () => void;
  /** The writer asked to comment on the selection. */
  requestComment: () => void;
}

interface Inputs {
  editor: RefObject<EditorHandle | null>;
  saving: DocumentSaving;
  claims: ArticleClaimsState;
  /** Brings the comments panel into view. */
  showPanel: () => void;
  /** Where the comments are shown: in a margin beside the article, and in a box at the selection. */
  placement: { margin: boolean; anchoredComposer: boolean };
  /** A draft is being written. */
  drafting: boolean;
  /** The article is being reviewed by the editor, which reads the saved article as edits and revisions do. */
  reviewing: boolean;
  /** The editor's undo depth, which tells the writer whether a revision they used is still the last thing done. */
  undoDepth: number;
}

const NO_COMMENTS: readonly CommentOut[] = [];

/** The order the article's comments are in now, or the one already held when it has not changed, so nothing is redrawn for nothing. */
function orderAfter(held: readonly string[], document: DocumentJSON): readonly string[] {
  const read = commentsInDocumentOrder(document);
  return read.length === held.length && read.every((id, index) => id === held[index]) ? held : read;
}

export function useArticleComments(article: ArticleRef, { editor, saving, claims, showPanel, placement, drafting, reviewing, undoDepth }: Inputs): ArticleComments {
  const { list, failed, refresh, refreshSoon, adopt } = useCommentList(article);
  const [order, setOrder] = useState<readonly string[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [focusCardId, setFocusCardId] = useState<string | null>(null);
  const [checked, setChecked] = useState<ReadonlySet<string>>(new Set());
  const [shown, setShown] = useState<ReadonlySet<string>>(new Set());
  const [unplaced, setUnplaced] = useState<readonly string[]>([]);
  const scrollTo = useRef<string | null>(null);
  const action = useAction();
  const { checkpoint } = useCheckpoint(saving, claims);

  const readOrder = useCallback(() => {
    const handle = editor.current;
    if (handle) setOrder((known) => orderAfter(known, handle.getDocument()));
  }, [editor]);

  // The article may be replaced without a change being reported (a newer copy loaded), and a save settles which comments the server keeps.
  const previousStatus = useRef(saving.status);
  useEffect(() => {
    readOrder();
    if (saving.status === 'saved' && previousStatus.current !== 'saved') refreshSoon();
    previousStatus.current = saving.status;
  }, [readOrder, saving.status, saving.revision, refreshSoon]);

  const comments = list?.comments ?? NO_COMMENTS;
  const numbers = useMemo(() => numberComments(comments, order), [comments, order]);
  const toReview = useMemo(() => (list ? proposalsToReview(list) : []), [list]);
  const outside = useMemo(() => (list ? outsideSuggestions(list) : []), [list]);
  const undoable = useMemo(() => (list ? appliedInLastRun(list, order) : []), [list, order]);
  // Notes on the whole article are answered by a revision, never by edits.
  const pendingIds = useMemo(() => selectionComments(comments).filter(({ status }) => status === 'pending').map(({ id }) => id), [comments]);

  const composer = useComposer(article, editor, refresh);
  const requestComment = () => {
    composer.open();
    if (!placement.anchoredComposer) showPanel();
  };

  const fixing = useFixing({
    article,
    saving,
    runningJobId: list?.run.running_job_id ?? null,
    refresh,
    refreshSoon,
    onNoConnection: claims.markConnectionMissing,
  });

  const checkLater = useCheckAfterReview(claims, toReview.length === 0);
  const afterPlacing = useCallback(async () => {
    await checkpoint();
    checkLater();
  }, [checkpoint, checkLater]);
  const decisions = useProposalDecisions({ article, editor, list, order, numbers, adopt, refresh, action, afterPlacing });
  const { held, unsent } = decisions;

  // What the article cannot place is a matter of how it reads now, not of what the server knows; edits already placed are not it.
  const view = useMemo<ProposalView>(() => ({ unplaced: new Set(unplaced.filter((id) => !held.has(id))), unsent }), [unplaced, held, unsent]);
  const cards = useMemo(() => (list ? buildCards(list, order, view) : []), [list, order, view]);
  const { edit, remove } = useCommentActions({ article, editor, refresh, action });
  const notes = useNotes({ article, list, refresh, action });
  const revision = useArticleRevision({
    article,
    editor,
    saving,
    claims,
    pending: notes.pending,
    fixing: fixing.running,
    drafting,
    reviewing,
    adopt,
    refreshComments: refresh,
    afterUse: afterPlacing,
    undoDepth,
  });

  const retry = async (card: CommentCard) => {
    if (card.proposal && !(await decisions.reject([card.proposal]))) return;
    await fixing.start([card.comment.id]);
  };

  const fixSelected = async () => {
    const ids = pendingIds.filter((id) => checked.has(id));
    setChecked(new Set());
    await fixing.start(ids);
  };

  const showInArticle = (card: CommentCard) => {
    setSelectedId((current) => (current === card.comment.id ? null : card.comment.id));
    const handle = editor.current;
    if (handle && !(card.proposal && handle.scrollToProposal(card.proposal.id))) handle.scrollToAnnotation('comment', card.comment.id);
  };

  const proposalsInArticle = useMemo<readonly EditorProposal[]>(
    () => (list?.proposals ?? []).filter((proposal) => proposal.status === 'pending' && !held.has(proposal.id) && (proposal.in_scope || shown.has(proposal.id))).map((proposal) => editorProposal(proposal, numbers)),
    [list, numbers, shown, held],
  );

  const showSuggestion = (proposal: EditProposalOut) => {
    if (shown.has(proposal.id)) {
      editor.current?.scrollToProposal(proposal.id);
      return;
    }
    scrollTo.current = proposal.id;
    setShown((current) => new Set([...current, proposal.id]));
  };

  // A suggestion is scrolled to once it has been drawn.
  useEffect(() => {
    const id = scrollTo.current;
    if (id === null || !proposalsInArticle.some((proposal) => proposal.id === id)) return;
    scrollTo.current = null;
    editor.current?.scrollToProposal(id);
  }, [editor, proposalsInArticle]);

  const commentsInArticle = useMemo<readonly EditorComment[]>(
    () => cards.map(({ comment, number }) => ({ id: comment.id, number, status: comment.status })),
    [cards],
  );

  return {
    loaded: list !== null,
    loadFailed: list === null && failed,
    reload: () => void refresh(),
    article,
    saving,
    connection: claims.connection,
    composer,
    cards,
    notes,
    total: cards.length + notes.notes.length,
    revision,
    reviewing,
    inMargin: placement.margin,
    anchoredComposer: placement.anchoredComposer,
    toReview,
    outside,
    undoable,
    fixing,
    lastRun: list?.run.last ?? null,
    busy: action.busy,
    problem: action.error,
    checked,
    pendingIds,
    toggleChecked: (commentId) =>
      setChecked((current) => {
        const next = new Set(current);
        if (!next.delete(commentId)) next.add(commentId);
        return next;
      }),
    selectedId,
    showInArticle,
    showSuggestion,
    edit,
    remove,
    decisions,
    fixSelected,
    retry,
    forEditor: { comments: commentsInArticle, proposals: proposalsInArticle, selectedCommentId: selectedId },
    documentChanged: (document) => setOrder((known) => orderAfter(known, document)),
    unplacedChanged: setUnplaced,
    commentClicked: (commentId) => {
      setSelectedId(commentId);
      // With the cards beside the text, the card is where the text is; otherwise the panel is brought up.
      if (!placement.margin) showPanel();
    },
    commentOpened: setFocusCardId,
    focusCardId,
    cardFocused: () => setFocusCardId(null),
    returnToArticle: () => {
      const handle = editor.current;
      if (!handle || !(selectedId !== null && handle.focusAnnotation('comment', selectedId))) handle?.focus();
    },
    requestComment,
  };
}
