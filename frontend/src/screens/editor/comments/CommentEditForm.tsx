import { useState } from 'react';

import { Button } from '@/ui/Button';
import { TextArea } from '@/ui/TextArea';

import { COMMENT_LIMIT } from './CommentComposer';

interface CommentEditFormProps<Item extends { body: string }> {
  /** What is being reworded: a comment, a note on the whole article, or a note of a review. */
  comment: Item;
  /** The field's name, which says which comment it changes. */
  label: string;
  /** Whether the new words were saved. */
  edit: (comment: Item, body: string) => Promise<boolean>;
  onDone: () => void;
}

/** Changing what a comment, a note on the whole article, or a note of a review says. Escape gives the change up. */
export function CommentEditForm<Item extends { body: string }>({ comment, label, edit, onDone }: CommentEditFormProps<Item>) {
  const [body, setBody] = useState(comment.body);
  const unchanged = body.trim() === comment.body || body.trim() === '';
  const save = async () => {
    if (await edit(comment, body)) onDone();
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
        label={label}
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
