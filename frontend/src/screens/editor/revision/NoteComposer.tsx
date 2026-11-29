import { useEffect, useRef, useState, type KeyboardEvent } from 'react';

import { Button } from '@/ui/Button';
import { TextArea } from '@/ui/TextArea';

import { COMMENT_LIMIT } from '../comments/CommentComposer';
import type { Notes } from '../comments/useNotes';

/** An example, and no more than that: it shows the kind of thing a note on the whole article is. */
const PLACEHOLDER = 'Lead with the failure, not the setup. Cut the second section in half.';

/** The control to add a note on the whole article, which opens a text area in its place. Ctrl or Cmd with Enter adds it; Escape gives it up. */
export function NoteComposer({ notes }: { notes: Notes }) {
  const [writing, setWriting] = useState(false);
  const [body, setBody] = useState('');
  const opener = useRef<HTMLButtonElement>(null);
  const empty = body.trim() === '';

  const wasWriting = useRef(false);

  // The field that had the focus is gone: the button that opened it is back, and is where the keyboard was.
  useEffect(() => {
    if (wasWriting.current && !writing) opener.current?.focus();
    wasWriting.current = writing;
  }, [writing]);

  const close = () => {
    setWriting(false);
    setBody('');
  };

  const add = async () => {
    if (!empty && (await notes.add(body))) close();
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void add();
    } else if (event.key === 'Escape') {
      event.stopPropagation();
      close();
    }
  };

  if (!writing) {
    return (
      <Button ref={opener} variant="secondary" size="sm" onClick={() => setWriting(true)}>
        Add a note on the whole article
      </Button>
    );
  }
  return (
    <form
      className="note-composer"
      aria-label="New note on the whole article"
      onSubmit={(event) => {
        event.preventDefault();
        void add();
      }}
    >
      <TextArea
        label="Note on the whole article"
        placeholder={PLACEHOLDER}
        value={body}
        maxLength={COMMENT_LIMIT}
        autoFocus
        onChange={(event) => setBody(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="comment-card__actions">
        <Button type="submit" variant="primary" size="sm" disabled={empty}>
          Add note
        </Button>
        <Button variant="quiet" size="sm" onClick={close}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
