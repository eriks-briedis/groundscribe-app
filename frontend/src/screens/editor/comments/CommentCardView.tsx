import { useEffect, useRef, useState, type CSSProperties, type ReactNode, type Ref } from 'react';

import type { EditProposalOut } from '@/api/comments';
import { Badge } from '@/ui/Badge';
import { Button } from '@/ui/Button';
import { Checkbox } from '@/ui/Checkbox';
import { Icon } from '@/ui/Icon';

import { IN_A_TABLE, type CardKind, type CommentCard } from './cards';
import { CommentEditForm } from './CommentEditForm';
import { excerpt } from './excerpt';
import type { ArticleComments } from './useArticleComments';

const STATUS: Record<CardKind, { word: string; tone: 'neutral' | 'primary' | 'danger' }> = {
  pending: { word: 'Pending', tone: 'neutral' },
  failed: { word: 'Pending', tone: 'neutral' },
  proposed: { word: 'Proposed', tone: 'primary' },
  unplaced: { word: 'Needs your decision', tone: 'danger' },
  stale: { word: 'Needs your decision', tone: 'danger' },
  unsent: { word: 'Not saved', tone: 'danger' },
  applied: { word: 'Applied', tone: 'neutral' },
  'by-hand': { word: 'By hand', tone: 'neutral' },
};

const STALE_SENTENCE = 'The text changed while this edit was being written, so it was not placed in the article.';
const UNPLACED_SENTENCE = 'The text here has changed, so this edit cannot be placed as it is.';
const UNSENT_SENTENCE = 'Your article has already changed, but the server could not be told.';

interface CardProps {
  card: CommentCard;
  comments: ArticleComments;
}

/**
 * Where the card is shown. In the panel it is a full card. Beside the article it is compact: the card that is not
 * selected is two lines and its state, and the one that is selected has everything the panel's card has.
 */
export type CardVariant = 'panel' | 'margin';

function figuresSentence(figures: readonly string[]): string {
  return `Contains figures that are not in your sources or the original text: ${figures.join(', ')}.`;
}

function Review({ proposal, answers }: { proposal: EditProposalOut; answers: readonly number[] }) {
  return (
    <>
      {proposal.note ? <p className="comment-card__note">{proposal.note}</p> : null}
      {proposal.unverified_figures.length > 0 ? (
        <p className="comment-card__warning">
          <Icon name="warning" size={15} />
          {figuresSentence(proposal.unverified_figures)}
        </p>
      ) : null}
      {answers.length > 1 ? <p className="muted comment-card__line">{`One edit answers comments ${answers.join(' and ')} together.`}</p> : null}
    </>
  );
}

interface ActProps {
  variant: 'primary' | 'secondary' | 'quiet';
  /** Not available at all, because there is no connection. */
  unavailable?: boolean;
  /** An action of the panel, or the run this button may have started, is under way: the button keeps the focus but does nothing. */
  waiting: boolean;
  onClick: () => void;
  children: ReactNode;
}

function Act({ variant, unavailable, waiting, onClick, children }: ActProps) {
  return (
    <Button size="sm" variant={variant} disabled={unavailable} aria-disabled={waiting || undefined} onClick={onClick}>
      {children}
    </Button>
  );
}

/** What can be done about the comment in its state. */
function Actions({ card, comments, onEdit }: CardProps & { onEdit: () => void }) {
  const { comment, proposal, kind, marked } = card;
  const { decisions, fixing } = comments;
  const waiting = comments.busy !== null;
  // Another run cannot start while one is going, and nothing is sent without a connection.
  // A run that this very button started must not take the focus away from it.
  // Edits are not written while the whole article is being revised or reviewed either: all of them read the saved article.
  const fixWaiting = waiting || fixing.running || comments.revision.run.running || comments.reviewing;
  const noConnection = comments.connection === 'none';

  if (kind === 'proposed' && proposal) {
    return (
      <>
        <Act variant="primary" waiting={waiting} onClick={() => void decisions.accept([proposal])}>
          Accept
        </Act>
        <Act variant="secondary" waiting={waiting} onClick={() => void decisions.reject([proposal])}>
          Reject
        </Act>
        <Act variant="secondary" unavailable={noConnection} waiting={fixWaiting} onClick={() => void comments.retry(card)}>
          Retry
        </Act>
      </>
    );
  }
  if (kind === 'unsent' && proposal) {
    return (
      <Act variant="primary" waiting={waiting} onClick={() => void decisions.resend(proposal)}>
        Try again
      </Act>
    );
  }
  if ((kind === 'stale' || kind === 'unplaced') && proposal) {
    return (
      <>
        <Act variant="primary" unavailable={noConnection} waiting={fixWaiting} onClick={() => void comments.retry(card)}>
          Fix again on the current text
        </Act>
        <Act variant="quiet" waiting={waiting} onClick={() => void decisions.reject([proposal])}>
          Dismiss
        </Act>
      </>
    );
  }
  if (kind === 'applied') {
    return (
      <>
        {marked && proposal ? (
          <Act variant="secondary" waiting={waiting} onClick={() => void decisions.undo([proposal])}>
            Undo
          </Act>
        ) : null}
        <Act variant="secondary" waiting={waiting} onClick={() => void comments.remove(comment.id)}>
          Done
        </Act>
      </>
    );
  }
  if (kind === 'by-hand') {
    return (
      <>
        <Act variant="quiet" waiting={waiting} onClick={onEdit}>
          Edit
        </Act>
        <Act variant="quiet" waiting={waiting} onClick={() => void comments.remove(comment.id)}>
          Delete
        </Act>
      </>
    );
  }
  return (
    <>
      <Act variant="primary" unavailable={noConnection} waiting={fixWaiting} onClick={() => void fixing.start([comment.id])}>
        {kind === 'failed' ? 'Try again' : 'Fix this'}
      </Act>
      <Act variant="quiet" waiting={waiting} onClick={onEdit}>
        Edit
      </Act>
      <Act variant="quiet" waiting={waiting} onClick={() => void comments.remove(comment.id)}>
        Delete
      </Act>
    </>
  );
}

interface CommentCardViewProps extends CardProps {
  variant?: CardVariant;
  /** Where the card stands, for a column that places its cards itself. */
  style?: CSSProperties;
  ref?: Ref<HTMLLIElement>;
}

/** One comment: what it asks, where it is, and what stands to be done with it. */
export function CommentCardView({ card, comments, variant = 'panel', style, ref }: CommentCardViewProps) {
  const { comment, number, kind, proposal, problem } = card;
  const [editing, setEditing] = useState(false);
  const selected = comments.selectedId === comment.id;
  const compact = variant === 'margin';
  const expanded = !compact || selected;
  const element = useRef<HTMLLIElement>(null);
  const head = useRef<HTMLButtonElement>(null);
  const { focusCardId, cardFocused } = comments;
  const status = STATUS[kind];
  const selectable = kind === 'pending' || kind === 'failed';
  const answers = proposal ? comments.cards.filter(({ comment: other }) => proposal.comment_ids.includes(other.id)).map((other) => other.number) : [];
  // Where the writer's keyboard goes when a comment is opened from the article: the card they can see.
  const takesFocus = compact === comments.inMargin;

  // A comment chosen in the article is brought into view here.
  useEffect(() => {
    if (selected && !compact) element.current?.scrollIntoView?.({ block: 'nearest' });
  }, [selected, compact]);

  // A comment opened from the keyboard in the article is where the keyboard goes next.
  useEffect(() => {
    if (focusCardId !== comment.id || !takesFocus) return;
    head.current?.focus();
    cardFocused();
  }, [focusCardId, comment.id, cardFocused, takesFocus]);

  const classes = ['comment-card', `comment-card--${kind}`, selected ? 'comment-card--selected' : '', compact ? 'comment-card--margin' : '', expanded ? '' : 'comment-card--collapsed']
    .filter(Boolean)
    .join(' ');
  return (
    <li ref={compact ? ref : element} className={classes} style={style} aria-current={selected || undefined}>
      {selectable && !compact ? (
        <Checkbox
          className="comment-card__select"
          label={<span className="visually-hidden">{`Select comment ${number}`}</span>}
          checked={comments.checked.has(comment.id)}
          onChange={() => comments.toggleChecked(comment.id)}
        />
      ) : null}
      <div className="comment-card__content">
        <div className="comment-card__top">
          <button ref={head} type="button" className="comment-card__head" aria-pressed={selected} title="Show in the article" onClick={() => comments.showInArticle(card)}>
            <span className="comment-card__number">{number}</span>
            <span className="comment-card__text">{comment.body}</span>
          </button>
          <Badge tone={status.tone} variant="outline">
            {status.word}
          </Badge>
        </div>
        {expanded ? (
          <>
            {compact ? null : <p className="muted comment-card__line">{`On: ${excerpt(comment.quote)}`}</p>}
            {kind === 'failed' ? <p className="failure comment-card__line">{comment.error}</p> : null}
            {kind === 'proposed' && proposal ? <Review proposal={proposal} answers={answers} /> : null}
            {kind === 'by-hand' ? <p className="comment-card__line">{IN_A_TABLE}</p> : null}
            {kind === 'stale' ? <p className="comment-card__line">{STALE_SENTENCE}</p> : null}
            {kind === 'unplaced' ? <p className="comment-card__line">{UNPLACED_SENTENCE}</p> : null}
            {kind === 'unsent' ? (
              <p className="failure comment-card__line" role="alert">
                {`${UNSENT_SENTENCE} ${problem ?? ''}`.trim()}
              </p>
            ) : null}
            {editing ? (
              <CommentEditForm comment={comment} label={`Edit comment ${number}`} edit={comments.edit} onDone={() => setEditing(false)} />
            ) : (
              <div className="comment-card__actions">
                <Actions card={card} comments={comments} onEdit={() => setEditing(true)} />
              </div>
            )}
          </>
        ) : null}
      </div>
    </li>
  );
}
