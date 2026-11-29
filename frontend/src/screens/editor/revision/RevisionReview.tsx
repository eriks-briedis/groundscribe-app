import { useMemo, type RefObject } from 'react';

import type { WaitingRevision } from '@/api/revision';
import { compareDocuments, markdownToDocument, type EditorHandle } from '@/editor';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';
import { Icon } from '@/ui/Icon';
import { useWindowWidth } from '@/ui/useWindowWidth';

import type { ProjectComments } from '../comments/useProjectComments';
import { sourcesCutSentence } from '../sourcesCut';

import { RevisionComparison } from './RevisionComparison';
import { CHANGED_SINCE, countsSentence, figuresSentence, removedCommentsSentence, withCodeSpans } from './reviewText';

/** The model's words as plain text, with what it wrote in backticks shown as code and the backticks left out. */
function ModelNote({ text }: { text: string }) {
  return (
    <p className="revision-review__model-note">
      {withCodeSpans(text).map((piece, index) => (piece.code ? <code key={index}>{piece.text}</code> : piece.text))}
    </p>
  );
}

interface ReviewSummaryProps {
  waiting: WaitingRevision;
  comments: ProjectComments;
  counts: string;
  /** How many of the comments on passages have their text in paragraphs the revision rewrites. */
  rewrittenComments: number;
}

/** What the writer needs to know before using a revision, above the comparison. */
function ReviewSummary({ waiting, comments, counts, rewrittenComments }: ReviewSummaryProps) {
  const { saving } = comments;
  const answered = comments.notes.notes.filter(({ id }) => waiting.comment_ids.includes(id));
  // Saved at another revision, or not saved yet: the paragraphs it rewrote were written from other text.
  const changedSince = saving.revision !== waiting.revision_ordinal || saving.status !== 'saved';
  const removed = removedCommentsSentence(rewrittenComments);

  return (
    <div className="revision-review__summary">
      {answered.length > 0 ? (
        <section aria-label="The notes it answers">
          <p className="eyebrow">{answered.length === 1 ? 'The note it answers' : 'The notes it answers'}</p>
          <ul className="revision-review__notes">
            {answered.map((note) => (
              <li key={note.id}>{note.body}</li>
            ))}
          </ul>
        </section>
      ) : null}
      {waiting.note ? (
        <section aria-label="What the model says">
          <p className="eyebrow">What the model says</p>
          <ModelNote text={waiting.note} />
        </section>
      ) : null}
      {waiting.unverified_figures.length > 0 ? (
        <p className="comment-card__warning">
          <Icon name="warning" size={15} />
          {figuresSentence(waiting.unverified_figures)}
        </p>
      ) : null}
      {waiting.sources_cut ? <p className="comment-card__warning">{sourcesCutSentence('revision')}</p> : null}
      {changedSince ? (
        <Banner tone="warning" className="revision-review__changed">
          {CHANGED_SINCE}
        </Banner>
      ) : null}
      <p className="revision-review__counts">{counts}</p>
      {removed !== null ? <p className="comment-card__warning"><Icon name="warning" size={15} />{removed}</p> : null}
    </div>
  );
}

interface RevisionReviewProps {
  waiting: WaitingRevision;
  comments: ProjectComments;
  editor: RefObject<EditorHandle | null>;
}

/** The revision beside the article it would replace: a dialog on a desktop, the whole screen on a phone. */
export function RevisionReview({ waiting, comments, editor }: RevisionReviewProps) {
  const { decisions } = comments.revision;
  const phone = useWindowWidth() === 'phone';
  const comparison = useMemo(() => {
    const current = editor.current?.getDocument();
    return current ? compareDocuments(current, markdownToDocument(waiting.markdown)) : null;
    // The article as it stands when the review is opened: what is typed after is shown by the warning, not redrawn under the writer.
  }, [editor, waiting.markdown]);

  const live = new Set(comments.cards.map(({ comment }) => comment.id));
  const rewrittenComments = comparison ? comparison.commentsLost.filter((id) => live.has(id)).length : 0;
  const waitingOn = decisions.busy || undefined;

  return (
    <Dialog
      open
      onClose={decisions.closeReview}
      title="Review the revision"
      width={phone ? 'full' : 1040}
      className="dialog--review"
      footer={
        <>
          <Button variant="primary" aria-disabled={waitingOn} onClick={() => void decisions.use()}>
            Use the revision
          </Button>
          <Button variant="secondary" aria-disabled={waitingOn} onClick={() => void decisions.discard()}>
            Discard
          </Button>
          <Button variant="quiet" onClick={decisions.closeReview}>
            Close
          </Button>
        </>
      }
    >
      {decisions.problem !== null ? (
        <p className="failure" role="alert">
          {decisions.problem}
        </p>
      ) : null}
      {comparison ? (
        <>
          <ReviewSummary waiting={waiting} comments={comments} counts={countsSentence(comparison.counts)} rewrittenComments={rewrittenComments} />
          <RevisionComparison rows={comparison.rows} />
        </>
      ) : (
        <p className="failure">The article could not be read, so it cannot be compared.</p>
      )}
    </Dialog>
  );
}
