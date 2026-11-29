import { useState, type KeyboardEvent } from 'react';

import { Button } from '@/ui/Button';
import { TextArea } from '@/ui/TextArea';

import type { Composer } from './useComposer';

/** The longest comment the server keeps. */
export const COMMENT_LIMIT = 2000;

/** Where a comment on the selected text is written. Ctrl or Cmd with Enter adds it; Escape gives it up. */
export function CommentComposer({ composer }: { composer: Composer }) {
  const [body, setBody] = useState('');
  const empty = body.trim() === '';

  const add = () => {
    if (!empty) void composer.submit(body);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      add();
    } else if (event.key === 'Escape') {
      event.stopPropagation();
      composer.cancel();
    }
  };

  return (
    <form
      className="comment-composer"
      aria-label="New comment"
      onSubmit={(event) => {
        event.preventDefault();
        add();
      }}
    >
      <p className="comment-composer__label" aria-hidden="true">
        New comment on the selection
      </p>
      <blockquote className="comment-composer__quote">{composer.text}</blockquote>
      <TextArea
        label={<span className="visually-hidden">New comment on the selection</span>}
        placeholder="What should change here?"
        value={body}
        maxLength={COMMENT_LIMIT}
        autoFocus
        error={composer.error}
        onChange={(event) => setBody(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="comment-composer__actions">
        <Button type="submit" variant="primary" size="sm" disabled={empty} aria-disabled={composer.busy || undefined}>
          Add comment
        </Button>
        <Button variant="quiet" size="sm" onClick={composer.cancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
