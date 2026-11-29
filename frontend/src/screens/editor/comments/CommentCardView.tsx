import { useEffect, useRef, useState, type ReactNode } from 'react';

import type { EditProposalOut } from '@/api/comments';
import { Badge } from '@/ui/Badge';
import { Button } from '@/ui/Button';
import { Checkbox } from '@/ui/Checkbox';
import { Icon } from '@/ui/Icon';
import { TextArea } from '@/ui/TextArea';

import type { CardKind, CommentCard } from './cards';
import { COMMENT_LIMIT } from './CommentComposer';
import { excerpt } from './excerpt';
import type { ProjectComments } from './useProjectComments';

const STATUS: Record<CardKind, { word: string; tone: 'neutral' | 'primary' | 'danger' }> = {
  pending: { word: 'Pending', tone: 'neutral' },
  failed: { word: 'Pending', tone: 'neutral' },
  proposed: { word: 'Proposed', tone: 'primary' },
  unplaced: { word: 'Needs your decision', tone: 'danger' },
  stale: { word: 'Needs your decision', tone: 'danger' },
  unsent: { word: 'Not saved', tone: 'danger' },
  applied: { word: 'Applied', tone: 'neutral' },
};

const STALE_SENTENCE = 'The text changed while this edit was being written, so it was not placed in the article.';
const UNPLACED_SENTENCE = 'The text here has changed, so this edit cannot be placed as it is.';
const UNSENT_SENTENCE = 'Your article has already changed, but the server could not be told.';

interface CardProps {
  card: CommentCard;
  comments: ProjectComments;
}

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

function EditForm({ card, comments, onDone }: CardProps & { onDone: () => void }) {
  const [body, setBody] = useState(card.comment.body);
  const unchanged = body.trim() === card.comment.body || body.trim() === '';
  const save = async () => {
    if (await comments.edit(card.comment, body)) onDone();
  };
  return (
    <form
      className="comment-card__edit"
      onSubmit={(event) => {
        event.preventDefault();
        if (!unchanged) void save();
      }}
    >
      <TextArea
        label={`Edit comment ${card.number}`}
        value={body}
        maxLength={COMMENT_LIMIT}
        autoFocus
        onChange={(event) => setBody(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Escape') {
            event.stopPropagation();
            onDone();
          }
        }}
      />
      <div className="comment-card__actions">
        <Button type="submit" variant="primary" size="sm" disabled={unchanged}>
          Save
        </Button>
        <Button variant="quiet" size="sm" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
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
  const fixWaiting = waiting || fixing.running;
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

/** One comment: what it asks, where it is, and what stands to be done with it. */
export function CommentCardView({ card, comments }: CardProps) {
  const { comment, number, kind, proposal, problem } = card;
  const [editing, setEditing] = useState(false);
  const selected = comments.selectedId === comment.id;
  const element = useRef<HTMLLIElement>(null);
  const head = useRef<HTMLButtonElement>(null);
  const { focusCardId, cardFocused } = comments;
  const status = STATUS[kind];
  const selectable = kind === 'pending' || kind === 'failed';
  const answers = proposal ? comments.cards.filter(({ comment: other }) => proposal.comment_ids.includes(other.id)).map((other) => other.number) : [];

  // A comment chosen in the article is brought into view here.
  useEffect(() => {
    if (selected) element.current?.scrollIntoView?.({ block: 'nearest' });
  }, [selected]);

  // A comment opened from the keyboard in the article is where the keyboard goes next.
  useEffect(() => {
    if (focusCardId !== comment.id) return;
    head.current?.focus();
    cardFocused();
  }, [focusCardId, comment.id, cardFocused]);

  return (
    <li ref={element} className={`comment-card comment-card--${kind}${selected ? ' comment-card--selected' : ''}`}>
      {selectable ? (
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
        <p className="muted comment-card__line">{`On: ${excerpt(comment.quote)}`}</p>
        {kind === 'failed' ? <p className="failure comment-card__line">{comment.error}</p> : null}
        {kind === 'proposed' && proposal ? <Review proposal={proposal} answers={answers} /> : null}
        {kind === 'stale' ? <p className="comment-card__line">{STALE_SENTENCE}</p> : null}
        {kind === 'unplaced' ? <p className="comment-card__line">{UNPLACED_SENTENCE}</p> : null}
        {kind === 'unsent' ? (
          <p className="failure comment-card__line" role="alert">
            {`${UNSENT_SENTENCE} ${problem ?? ''}`.trim()}
          </p>
        ) : null}
        {editing ? (
          <EditForm card={card} comments={comments} onDone={() => setEditing(false)} />
        ) : (
          <div className="comment-card__actions">
            <Actions card={card} comments={comments} onEdit={() => setEditing(true)} />
          </div>
        )}
      </div>
    </li>
  );
}
