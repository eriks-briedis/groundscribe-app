import { useCallback, useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { saveComment } from '@/api/comments';
import { ApiError } from '@/api/client';
import type { EditorHandle } from '@/editor';

import { newCommentId } from './commentId';

/** The longest quote the server keeps. */
const QUOTE_LIMIT = 2000;

export interface Composer {
  /** The selected text the new comment is about, while it is being written. `null` when no comment is being written. */
  text: string | null;
  /** Why the comment could not be added. */
  error: string | null;
  busy: boolean;
  /** Starts a comment on the editor's selection. Nothing happens without one. */
  open: () => void;
  cancel: () => void;
  /** Marks the selection and saves the comment. Ends with the composer closed, or with the reason it could not be added. */
  submit: (body: string) => Promise<void>;
}

const firstCharacters = (text: string) => Array.from(text).slice(0, QUOTE_LIMIT).join('');

/** Writing a new comment on selected text. */
export function useComposer(article: ArticleRef, editor: RefObject<EditorHandle | null>, onAdded: () => Promise<void>): Composer {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const open = useCallback(() => {
    const selection = editor.current?.getSelection();
    if (!selection || selection.empty) return;
    setText(selection.text);
    setError(null);
  }, [editor]);

  const cancel = useCallback(() => {
    setText(null);
    setError(null);
    editor.current?.focus();
  }, [editor]);

  const submit = async (body: string) => {
    const handle = editor.current;
    if (!handle || text === null || busy) return;
    const selection = handle.getSelection();
    if (selection.empty || selection.text !== text) {
      setError('The selection changed. Select the text again and press Comment on selection.');
      return;
    }
    // The browser makes the id, so the mark and the row can be made side by side and the mark is in the article at once.
    const id = newCommentId();
    if (!handle.addComment(id)) {
      // A selection can reach across a line end and still hold no text a mark could sit on.
      setError('Select some text first.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await saveComment(article, id, { body: body.trim(), quote: firstCharacters(text), scope: 'selection' });
    } catch (failure) {
      handle.removeAnnotation('comment', id);
      setError(failure instanceof ApiError ? failure.detail : 'The comment could not be saved. Try again.');
      return;
    } finally {
      setBusy(false);
    }
    setText(null);
    handle.focusAfterSelection();
    await onAdded();
  };

  return { text, error, busy, open, cancel, submit };
}
