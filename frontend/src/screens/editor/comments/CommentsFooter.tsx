import { Button } from '@/ui/Button';

import { MissingConnection } from '../claims/MissingConnection';

import { CHECK_DELAY_MS } from './useCheckAfterReview';
import type { ProjectComments } from './useProjectComments';

const FIX_EXPLANATION =
  'Sends each selection, nearby context, linked source passages and your instruction to your model endpoint. You can keep editing while it runs. Nothing changes in the article until you accept a proposal.';

const REVIEW_EXPLANATION = `Accepting saves a new version. You can undo a single change or the whole batch. Your claims are checked again once every edit is decided, or ${CHECK_DELAY_MS / 1000} seconds after the last one you accepted. Text you did not select keeps its annotations.`;

function Review({ comments }: { comments: ProjectComments }) {
  const { toReview, undoable, decisions } = comments;
  const waiting = comments.busy !== null || undefined;
  return (
    <div className="comments-footer__group">
      <div className="comments-footer__buttons">
        {toReview.length > 0 ? (
          <>
            <Button variant="primary" aria-disabled={waiting} onClick={() => void decisions.accept(toReview)}>
              {`Accept all (${toReview.length})`}
            </Button>
            <Button variant="secondary" aria-disabled={waiting} onClick={() => void decisions.reject(toReview)}>
              Reject all
            </Button>
          </>
        ) : null}
        {undoable.length > 0 ? (
          <Button variant="secondary" aria-disabled={waiting} onClick={() => void decisions.undo(undoable)}>
            {`Undo all (${undoable.length})`}
          </Button>
        ) : null}
      </div>
      <p className="muted comments-footer__note">{REVIEW_EXPLANATION}</p>
    </div>
  );
}

function Fix({ comments }: { comments: ProjectComments }) {
  const { pendingIds, checked, fixing, connection } = comments;
  const selected = pendingIds.filter((id) => checked.has(id)).length;
  const noConnection = connection === 'none';
  // Waiting rather than disabled once a run has started, so the button that started it keeps the focus.
  // Nor are edits written while the whole article is being revised or reviewed: all of them read the saved article.
  const waiting = fixing.running || comments.revision.run.running || comments.reviewing || undefined;
  return (
    <div className="comments-footer__group">
      <div className="comments-footer__buttons">
        <Button variant="secondary" disabled={noConnection} aria-disabled={waiting ?? (selected === 0 || undefined)} onClick={() => void comments.fixSelected()}>
          {`Fix selected (${selected})`}
        </Button>
        <Button variant="primary" disabled={noConnection} aria-disabled={waiting} onClick={() => void fixing.start(null)}>
          {`Fix all pending (${pendingIds.length})`}
        </Button>
      </div>
      {connection === 'none' ? <MissingConnection what="Fixing" saving={comments.saving} className="comments-footer__note" /> : <p className="muted comments-footer__note">{FIX_EXPLANATION}</p>}
    </div>
  );
}

/** What can be done with the comments as a whole: review what was proposed, or send what is pending. */
export function CommentsFooter({ comments }: { comments: ProjectComments }) {
  const reviewing = comments.toReview.length > 0 || comments.undoable.length > 0;
  const fixing = comments.pendingIds.length > 0;
  if (!reviewing && !fixing) return null;
  return (
    <footer className="comments-footer">
      {reviewing ? <Review comments={comments} /> : null}
      {fixing ? <Fix comments={comments} /> : null}
    </footer>
  );
}
