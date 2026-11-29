import type { EditProposalOut } from '@/api/comments';
import { Button } from '@/ui/Button';

import { excerpt } from './excerpt';
import type { ProjectComments } from './useProjectComments';

const NO_REASON = 'The model suggests changing this text as well.';

function Suggestion({ proposal, comments }: { proposal: EditProposalOut; comments: ProjectComments }) {
  const waiting = comments.busy !== null || undefined;
  const stale = proposal.status === 'stale';
  return (
    <li className="comment-card comment-card--outside">
      <div className="comment-card__content">
        <p className="comment-card__line">{proposal.note ?? NO_REASON}</p>
        <p className="muted comment-card__line">{`On: ${excerpt(proposal.target.quote)}`}</p>
        {stale ? <p className="comment-card__line">The text changed, so this suggestion cannot be placed.</p> : null}
        <div className="comment-card__actions">
          {stale ? null : (
            <>
              <Button size="sm" variant="secondary" onClick={() => comments.showSuggestion(proposal)}>
                Show suggestion
              </Button>
              <Button size="sm" variant="primary" aria-disabled={waiting} onClick={() => void comments.decisions.accept([proposal])}>
                Accept
              </Button>
            </>
          )}
          <Button size="sm" variant="quiet" aria-disabled={waiting} onClick={() => void comments.decisions.reject([proposal])}>
            Ignore
          </Button>
        </div>
      </div>
    </li>
  );
}

/** What the model would change beyond the writer's selections. None of it is applied with the rest. */
export function OutsideSuggestions({ comments }: { comments: ProjectComments }) {
  const { outside } = comments;
  if (outside.length === 0) return null;
  return (
    <section className="comments-outside" aria-labelledby="comments-outside-title">
      <h3 id="comments-outside-title" className="eyebrow">{`Outside your selections · ${outside.length}`}</h3>
      <p className="muted comments-outside__note">Not applied, because you did not select that text. Each one is yours to accept or ignore.</p>
      <ul className="comment-list">
        {outside.map((proposal) => (
          <Suggestion key={proposal.id} proposal={proposal} comments={comments} />
        ))}
      </ul>
    </section>
  );
}
