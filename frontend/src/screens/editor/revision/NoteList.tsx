import { useState } from 'react';

import type { CommentOut } from '@/api/comments';
import { Badge } from '@/ui/Badge';
import { Button } from '@/ui/Button';

import { CommentEditForm } from '../comments/CommentEditForm';
import type { ArticleComments } from '../comments/useArticleComments';

const STATUS: Record<CommentOut['status'], { word: string; tone: 'neutral' | 'primary' }> = {
  pending: { word: 'Pending', tone: 'neutral' },
  proposed: { word: 'Revision ready', tone: 'primary' },
  applied: { word: 'Applied', tone: 'neutral' },
};

function Note({ note, comments }: { note: CommentOut; comments: ArticleComments }) {
  const [editing, setEditing] = useState(false);
  const status = STATUS[note.status];
  // Words that change while the model writes would make the revision answer words that no longer stand.
  const waiting = comments.busy !== null || comments.revision.run.running || undefined;

  return (
    <li className={`note note--${note.status}`}>
      <div className="note__top">
        <p className="note__text">{note.body}</p>
        <Badge tone={status.tone} variant="outline">
          {status.word}
        </Badge>
      </div>
      {editing ? (
        <CommentEditForm comment={note} label="Edit note" edit={comments.edit} onDone={() => setEditing(false)} />
      ) : (
        <div className="comment-card__actions">
          {note.status === 'applied' ? (
            <Button size="sm" variant="secondary" aria-disabled={waiting} onClick={() => void comments.remove(note.id)}>
              Done
            </Button>
          ) : (
            <>
              <Button size="sm" variant="quiet" aria-disabled={waiting} onClick={() => setEditing(true)}>
                Edit
              </Button>
              <Button size="sm" variant="quiet" aria-disabled={waiting} onClick={() => void comments.remove(note.id)}>
                Delete
              </Button>
            </>
          )}
        </div>
      )}
    </li>
  );
}

/** The notes on the whole article, each with its state and what can be done with it. Not numbered: they have no place in the text to be numbered by. */
export function NoteList({ comments }: { comments: ArticleComments }) {
  const { notes } = comments.notes;
  if (notes.length === 0) return null;
  return (
    <ul className="note-list" aria-label="Notes on the whole article">
      {notes.map((note) => (
        <Note key={note.id} note={note} comments={comments} />
      ))}
    </ul>
  );
}
