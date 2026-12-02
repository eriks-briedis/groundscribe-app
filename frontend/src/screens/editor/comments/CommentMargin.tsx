import { useCallback, useRef, useState } from 'react';

import type { CommentPositions } from '@/editor';

import { CommentCardView } from './CommentCardView';
import { layoutMargin, type MarginItem } from './marginLayout';
import type { ArticleComments } from './useArticleComments';

/** What a card is taken to be tall until it has been measured. */
const GUESSED_HEIGHT = 76;

/** The heights of the cards as they are drawn, kept current as a card grows or shrinks. */
function useCardHeights() {
  const [heights, setHeights] = useState<ReadonlyMap<string, number>>(new Map());
  const observer = useRef<ResizeObserver | null>(null);
  // One callback for each card, so that a card is not taken out of the observer and put back with every render.
  const callbacks = useRef(new Map<string, (node: HTMLLIElement | null) => (() => void) | undefined>());

  const watch = useCallback((id: string) => {
    const known = callbacks.current.get(id);
    if (known) return known;
    const made = (node: HTMLLIElement | null) => {
      if (!node || typeof ResizeObserver === 'undefined') return undefined;
      observer.current ??= new ResizeObserver((entries) => {
        setHeights((current) => {
          const next = new Map(current);
          for (const { target } of entries) {
            const cardId = (target as HTMLElement).dataset.cardId;
            if (cardId !== undefined) next.set(cardId, (target as HTMLElement).offsetHeight);
          }
          return [...next].every(([key, height]) => current.get(key) === height) && next.size === current.size ? current : next;
        });
      });
      node.dataset.cardId = id;
      const watching = observer.current;
      watching.observe(node);
      return () => watching.unobserve(node);
    };
    callbacks.current.set(id, made);
    return made;
  }, []);

  return { heights, watch };
}

interface CommentMarginProps {
  comments: ArticleComments;
  /** Where each comment's text starts. */
  positions: CommentPositions;
}

/** The comments on passages, beside the article, each level with its text. Another place to see what the panel lists. */
export function CommentMargin({ comments, positions }: CommentMarginProps) {
  const { heights, watch } = useCardHeights();
  // In the order of the text; a comment whose text is not in the article has no place here.
  const placed = comments.cards.filter(({ comment }) => positions.has(comment.id));
  const items: MarginItem[] = placed.map(({ comment }) => ({ id: comment.id, anchor: positions.get(comment.id) ?? 0, height: heights.get(comment.id) ?? GUESSED_HEIGHT }));
  const tops = layoutMargin(items, comments.selectedId);

  return (
    <ul className="comment-margin">
      {placed.map((card) => (
        <CommentCardView key={card.comment.id} card={card} comments={comments} variant="margin" ref={watch(card.comment.id)} style={{ top: tops.get(card.comment.id) ?? 0 }} />
      ))}
    </ul>
  );
}
