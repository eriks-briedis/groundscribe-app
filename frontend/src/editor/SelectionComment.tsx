/**
 * The small button that comes up beside selected text, and the box a comment is written in at the same spot.
 *
 * The button never takes the focus or the selection away from the article: it is pressed with the pointer
 * without a focus change, and a keyboard reaches it with Tab from the article. It only shows while the
 * article or the button itself has the focus, so that it is gone once the writer has gone elsewhere.
 * While the box is open it stays where the selection was, even if the selection changes under it.
 */
import type { Editor } from '@tiptap/core';
import { useEditorState } from '@tiptap/react';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';

import { Icon } from '@/ui/Icon';

/**
 * Where the button for a comment on the selection floats:
 * - `beside`: in the margin next to the sheet, level with the selection;
 * - `above`: just above where the selection starts;
 * - `edge`: at the right edge of the sheet, on the line the selection starts on. For a phone, whose own
 *   selection menu is above the selection and would cover a button there.
 */
export type CommentPlacement = 'beside' | 'above' | 'edge';

interface Anchor {
  /** The top of the line the selection starts on, from the top of the element the button is in. */
  top: number;
  left: number;
  /** The bottom of the line it ends on. */
  bottom: number;
}

const BUTTON_SIZE = 32;
const GAP = 6;

function coordinates(editor: Editor, from: number, to: number): { start: DOMRect | null; end: DOMRect | null } {
  const at = (pos: number) => {
    try {
      const { top, bottom, left, right } = editor.view.coordsAtPos(pos);
      return new DOMRect(left, top, right - left, bottom - top);
    } catch {
      // Without layout, as in a test, a position has no place on the screen.
      return null;
    }
  };
  return { start: at(from), end: at(to) };
}

interface SelectionCommentProps {
  editor: Editor;
  placement: CommentPlacement;
  /** Without it there is no button. */
  onRequest?: () => void;
  /** The box a comment is written in, while there is one. */
  composer?: ReactNode;
}

export function SelectionComment({ editor, placement, onRequest, composer }: SelectionCommentProps) {
  const { from, to, hasText, focused } = useEditorState({
    editor,
    selector: ({ editor: current }) => {
      const { from: start, to: end, empty } = current.state.selection;
      return { from: start, to: end, hasText: !empty && current.state.doc.textBetween(start, end, ' ').trim() !== '', focused: current.isFocused };
    },
  });
  const [buttonFocused, setButtonFocused] = useState(false);
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  const writing = composer !== undefined && composer !== null;

  const measure = useCallback(() => {
    const parent = frame.current?.parentElement;
    if (!parent) return;
    const origin = parent.getBoundingClientRect();
    const { start, end } = coordinates(editor, from, to);
    const next = { top: (start?.top ?? origin.top) - origin.top, left: (start?.left ?? origin.left) - origin.left, bottom: (end?.bottom ?? origin.top) - origin.top };
    setAnchor((known) => (known && known.top === next.top && known.left === next.left && known.bottom === next.bottom ? known : next));
  }, [editor, from, to]);

  // Measured when the selection moves, and again when the text round it moves: a new line above pushes the selection down.
  useLayoutEffect(() => {
    if (hasText) measure();
  }, [hasText, measure]);
  useEffect(() => {
    if (!hasText) return undefined;
    editor.on('transaction', measure);
    const parent = frame.current?.parentElement;
    const resize = typeof ResizeObserver === 'undefined' || !parent ? null : new ResizeObserver(measure);
    if (parent) resize?.observe(parent);
    return () => {
      editor.off('transaction', measure);
      resize?.disconnect();
    };
  }, [editor, hasText, measure]);

  const showButton = onRequest !== undefined && !writing && hasText && (focused || buttonFocused) && anchor !== null;
  const style = (() => {
    if (anchor === null) return undefined;
    if (placement === 'above') return { top: Math.max(anchor.top - BUTTON_SIZE - GAP, 0), left: Math.max(anchor.left - BUTTON_SIZE / 2, 0) };
    return { top: anchor.top };
  })();
  const boxStyle = anchor === null ? undefined : placement === 'beside' ? { top: anchor.top } : { top: anchor.bottom + GAP, left: Math.max(anchor.left - BUTTON_SIZE / 2, 0) };

  return (
    <div ref={frame} className={`selection-comment selection-comment--${placement}`}>
      {showButton ? (
        <button
          type="button"
          className="selection-comment__button"
          style={style}
          aria-label="Comment on selection"
          title="Comment on selection"
          // A press must not move the focus out of the article, which would drop the selection's highlight.
          onMouseDown={(event) => event.preventDefault()}
          onFocus={() => setButtonFocused(true)}
          onBlur={() => setButtonFocused(false)}
          onClick={onRequest}
        >
          <Icon name="comment" size={18} />
        </button>
      ) : null}
      {writing ? (
        <div className="selection-comment__box" style={boxStyle}>
          {composer}
        </div>
      ) : null}
    </div>
  );
}
