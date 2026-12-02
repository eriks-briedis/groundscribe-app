import type { ArticleRef } from '@/api/articles';
import { buildPath } from '@/app/router';
import { Button } from '@/ui/Button';
import { IconButton } from '@/ui/IconButton';

import { LeavingLink } from './LeavingLink';
import { reviewBlockTitle, type ReviewBlock } from './review/reviewBlock';
import { SaveStatus } from './SaveStatus';
import type { DocumentSaving } from './useDocumentSaving';

interface EditorActionsProps {
  article: ArticleRef;
  saving: DocumentSaving;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
  /** Edits the model proposed that are waiting for a decision. */
  unapplied: number;
  /** The whole article is being revised, so a draft would be written against text that is about to change. */
  revising: boolean;
  /** The editor is reading the article. */
  reviewing: boolean;
  /** Asking the model for an editorial review. */
  review: { blocked: ReviewBlock | null; onOpen: () => void };
}

/** The right-hand side of the wide header: where saving stands, undo and redo, and the ways on. */
export function EditorActions({ article, saving, canUndo, canRedo, onUndo, onRedo, unapplied, revising, reviewing, review }: EditorActionsProps) {
  const busyWith = revising ? 'revised' : reviewing ? 'reviewed' : null;
  return (
    <>
      <SaveStatus saving={saving} unapplied={unapplied} />
      <IconButton icon="undo" label="Undo" disabled={!canUndo} onClick={onUndo} />
      <IconButton icon="redo" label="Redo" disabled={!canRedo} onClick={onRedo} />
      {busyWith !== null ? (
        <Button variant="secondary" disabled title={`The article is being ${busyWith}. A draft can be written when that is over.`}>
          Draft
        </Button>
      ) : (
        <LeavingLink to={buildPath('/projects/:projectId/articles/:articleId/draft', { ...article })} variant="secondary" saving={saving}>
          Draft
        </LeavingLink>
      )}
      <Button variant="secondary" disabled={review.blocked !== null} title={reviewBlockTitle(review.blocked)} onClick={review.onOpen}>
        Review article
      </Button>
      <LeavingLink to={buildPath('/projects/:projectId/articles/:articleId/versions', { ...article })} variant="quiet" saving={saving}>
        Versions
      </LeavingLink>
      <LeavingLink to={buildPath('/projects/:projectId/articles/:articleId/export', { ...article })} variant="primary" saving={saving}>
        Export
      </LeavingLink>
    </>
  );
}

interface EditorCompactActionsProps {
  saving: DocumentSaving;
  unapplied: number;
  /** Where the comments have no column of their own and the header has room for a button, this opens them. */
  comments?: { count: number; onOpen: () => void };
}

/** What stays in the header's row beside the menu: where saving stands, and the way to the comments. */
export function EditorCompactActions({ saving, unapplied, comments }: EditorCompactActionsProps) {
  return (
    <>
      <SaveStatus saving={saving} unapplied={unapplied} />
      {comments ? (
        <Button variant="quiet" size="lg" onClick={comments.onOpen}>
          {`Comments · ${comments.count}`}
        </Button>
      ) : null}
    </>
  );
}
