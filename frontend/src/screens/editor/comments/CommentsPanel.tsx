import type { EditProposalOut } from '@/api/comments';
import { Button } from '@/ui/Button';

import { WholeArticle } from '../revision/WholeArticle';
import { CommentCardView } from './CommentCardView';
import { CommentComposer } from './CommentComposer';
import { CommentsFooter } from './CommentsFooter';
import { OutsideSuggestions } from './OutsideSuggestions';
import { RunStatus } from './RunStatus';
import type { ProjectComments } from './useProjectComments';

const HOW_TO_COMMENT = 'Select text in the article and press Comment on selection to say what should change.';

/** Where the edits waiting for a decision come from, and that the article has not been touched by them. */
function ReviewNote({ proposals }: { proposals: readonly EditProposalOut[] }) {
  const revisions = new Set(proposals.map(({ revision_ordinal: revision }) => revision));
  const [only] = revisions;
  const source = revisions.size === 1 ? `written against revision ${only}` : 'written against earlier revisions';
  return <p className="muted comments-panel__note">{`${proposals.length === 1 ? 'One edit was' : `${proposals.length} edits were`} ${source}. Nothing is in the article until you accept it.`}</p>;
}

interface CommentsPanelProps {
  comments: ProjectComments;
  /** Escape takes the focus back to the article. Left out where the panel is in a dialog, which closes on Escape itself. */
  returnsToArticle?: boolean;
}

/** The comments of the article: the one being written, the ones made, what was proposed for them, and what to do with them all. */
export function CommentsPanel({ comments, returnsToArticle = false }: CommentsPanelProps) {
  const { composer, cards, loaded, loadFailed } = comments;
  const empty = loaded && cards.length === 0 && composer.text === null && comments.outside.length === 0;

  return (
    <section
      className="comments-panel"
      aria-label="Comments"
      onKeyDown={returnsToArticle ? (event) => event.key === 'Escape' && !event.defaultPrevented && comments.returnToArticle() : undefined}
    >
      <div className="comments-panel__body">
        {comments.problem !== null ? (
          <p className="failure comments-panel__problem" role="alert">
            {comments.problem}
          </p>
        ) : null}
        {/* What is being written comes first, as it did, so that it is where the keyboard is when the panel opens. */}
        {composer.text !== null && !comments.anchoredComposer ? <CommentComposer composer={composer} /> : null}
        <WholeArticle comments={comments} />
        <div className="comments-panel__passages">
          <h2 className="comments-panel__heading">
            Comments on the text
          </h2>
          <RunStatus fixing={comments.fixing} lastRun={comments.lastRun} projectId={comments.projectId} saving={comments.saving} />
          {comments.toReview.length > 0 ? <ReviewNote proposals={comments.toReview} /> : null}
          {loadFailed ? (
            <div className="comments-panel__problem">
              <p className="failure">The comments could not be read.</p>
              <Button size="sm" variant="secondary" onClick={comments.reload}>
                Try again
              </Button>
            </div>
          ) : null}
          {empty ? <p className="muted comments-panel__empty">{HOW_TO_COMMENT}</p> : null}
          {cards.length > 0 ? (
            <ul className="comment-list">
              {cards.map((card) => (
                <CommentCardView key={card.comment.id} card={card} comments={comments} />
              ))}
            </ul>
          ) : null}
          <OutsideSuggestions comments={comments} />
        </div>
      </div>
      <CommentsFooter comments={comments} />
    </section>
  );
}
