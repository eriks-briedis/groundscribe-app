import { useId, useState } from 'react';

import { Badge } from '@/ui/Badge';
import { Button } from '@/ui/Button';

import { excerpt } from '../comments/excerpt';

import { decidedSummary, KIND_LABEL } from './notes';
import type { ProjectReview } from './useProjectReview';

/** The notes that were decided, folded into one line: how many were accepted and how many discarded. Opened, each can be taken back. */
export function DecidedNotes({ review }: { review: ProjectReview }) {
  const { decided, decisions } = review;
  const [shown, setShown] = useState(false);
  const listId = useId();
  if (decided.length === 0) return null;
  const waiting = decisions.busy !== null || undefined;

  return (
    <div className="review-decided">
      <button type="button" className="review-decided__toggle" aria-expanded={shown} aria-controls={shown ? listId : undefined} onClick={() => setShown(!shown)}>
        {decidedSummary(decided)}
      </button>
      {shown ? (
        <ul id={listId} className="review-decided__list" aria-label="Decided notes">
          {decided.map((note) => (
            <li key={note.id} className="review-decided__note" data-note-id={note.id}>
              <div className="review-decided__top">
                <Badge variant="outline">{KIND_LABEL[note.kind]}</Badge>
                <span className="muted review-decided__status">{note.status === 'accepted' ? 'Accepted' : 'Discarded'}</span>
              </div>
              <p className="review-decided__body">{note.body}</p>
              {note.quote === '' ? null : <p className="muted comment-card__line">{`On: ${excerpt(note.quote)}`}</p>}
              {note.status === 'accepted' && note.comment_id !== null && !decisions.hasComment(note.comment_id) ? (
                <p className="muted comment-card__line">The comment it made has been removed.</p>
              ) : null}
              <div className="comment-card__actions">
                <Button size="sm" variant="secondary" aria-disabled={waiting} onClick={() => void decisions.undo(note)}>
                  Undo
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
