/**
 * Where each comment's text starts, for a column beside the sheet that wants to be level with it.
 *
 * Offsets are from the top of the page the sheet lies on, which is where the column starts, so they
 * stay true while the canvas scrolls. They are measured again whenever the text or its width changes:
 * an edit, a window resize, a font arriving.
 */
import type { Editor } from '@tiptap/core';
import { useCallback, useEffect, useState, type RefObject } from 'react';

import { ANNOTATION_DOM_ATTRIBUTE } from './schema/annotations';

/** The offset of each comment's first line from the top of the page, by comment id. A comment not in the text has none. */
export type CommentPositions = ReadonlyMap<string, number>;

const NONE: CommentPositions = new Map();

const same = (a: CommentPositions, b: CommentPositions) => a.size === b.size && [...a].every(([id, top]) => b.get(id) === top);

function measure(editor: Editor, page: HTMLElement): CommentPositions {
  const origin = page.getBoundingClientRect().top;
  const positions = new Map<string, number>();
  const attribute = ANNOTATION_DOM_ATTRIBUTE.comment;
  for (const element of editor.view.dom.querySelectorAll(`[${attribute}]`)) {
    const id = element.getAttribute(attribute);
    // The badge after the text carries the id too; the text comes first.
    if (id === null || positions.has(id) || element.classList.contains('comment-badge')) continue;
    positions.set(id, Math.round(element.getBoundingClientRect().top - origin));
  }
  return positions;
}

export function useCommentPositions(editor: Editor, page: RefObject<HTMLElement | null>, enabled: boolean): CommentPositions {
  const [positions, setPositions] = useState<CommentPositions>(NONE);

  const update = useCallback(() => {
    const element = page.current;
    if (!enabled || !element) return;
    const next = measure(editor, element);
    setPositions((known) => (same(known, next) ? known : next));
  }, [editor, page, enabled]);

  useEffect(() => {
    if (!enabled) {
      setPositions(NONE);
      return undefined;
    }
    update();
    editor.on('transaction', update);
    const element = page.current;
    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(update);
    if (element) resize?.observe(element);
    // A web font changes the line breaks, and so where every later paragraph starts.
    const fonts = document.fonts as FontFaceSet | undefined;
    fonts?.addEventListener?.('loadingdone', update);
    return () => {
      editor.off('transaction', update);
      resize?.disconnect();
      fonts?.removeEventListener?.('loadingdone', update);
    };
  }, [editor, page, enabled, update]);

  return enabled ? positions : NONE;
}
