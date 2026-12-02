import { useState } from 'react';

import type { ReviewNote } from '@/api/review';
import { Badge } from '@/ui/Badge';
import { Button } from '@/ui/Button';

import { CommentEditForm } from '../comments/CommentEditForm';
import { excerpt } from '../comments/excerpt';

import { anchorOf, KIND_LABEL } from './notes';
import type { ArticleReview } from './useArticleReview';

const GONE_SENTENCE = 'This passage is not in the article any more.';
const ADJUST_HINT = 'Saving accepts the note with these words.';

interface NoteProps {
  note: ReviewNote;
  review: ArticleReview;
}

/** One note of the editor: what kind it is, the passage it is about, what to change, and what stands to be done with it. */
export function ReviewNoteCard({ note, review }: NoteProps) {
  const { decisions } = review;
  const [adjusting, setAdjusting] = useState(false);
  const selected = decisions.shownId === note.id;
  const waiting = decisions.busy !== null || undefined;
  const isGone = decisions.gone.has(note.id);
  const passage = anchorOf(note) !== null;

  return (
    <li className={selected ? 'review-note review-note--selected' : 'review-note'} data-note-id={note.id} aria-current={selected || undefined}>
      <div className="review-note__top">
        <Badge variant="outline">{KIND_LABEL[note.kind]}</Badge>
      </div>
      {passage ? (
        <button type="button" className="review-note__passage" title="Show in the article" onClick={() => decisions.show(note)}>
          {`On: ${excerpt(note.quote)}`}
        </button>
      ) : (
        <p className="muted comment-card__line">On the whole article</p>
      )}
      <p className="review-note__body">{note.body}</p>
      {isGone ? <p className="comment-card__line">{GONE_SENTENCE}</p> : null}
      {adjusting ? (
        <>
          <p className="muted comment-card__line">{ADJUST_HINT}</p>
          <CommentEditForm comment={note} label={`Adjust the ${KIND_LABEL[note.kind].toLowerCase()} note`} edit={decisions.accept} onDone={() => setAdjusting(false)} />
        </>
      ) : (
        <div className="comment-card__actions review-note__actions">
          <Button size="sm" variant="primary" aria-disabled={waiting} onClick={() => void decisions.accept(note)}>
            Accept
          </Button>
          <Button size="sm" variant="secondary" aria-disabled={waiting} onClick={() => setAdjusting(true)}>
            Adjust
          </Button>
          {isGone ? (
            <Button size="sm" variant="secondary" aria-disabled={waiting} onClick={() => void decisions.keepOnWholeArticle(note)}>
              Keep as a note on the whole article
            </Button>
          ) : null}
          <Button size="sm" variant="quiet" aria-disabled={waiting} onClick={() => void decisions.discard(note)}>
            Discard
          </Button>
        </div>
      )}
    </li>
  );
}
