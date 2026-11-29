/** Where the cards in the margin stand: level with their text, and clear of each other. */

export interface MarginItem {
  id: string;
  /** Where its text starts, from the top of the margin. */
  anchor: number;
  /** How tall the card is. */
  height: number;
}

/** The space left between two cards. */
export const CARD_GAP = 8;

/**
 * The top of each card, in the order given (the order of the text).
 *
 * A card stands level with its text unless another is in the way, and then it is pushed down. The selected
 * card is the exception: it keeps its place exactly, and the cards before it make room by moving up, the
 * cards after it by moving down, as comments do in a word processor.
 */
export function layoutMargin(items: readonly MarginItem[], selectedId: string | null, gap = CARD_GAP): Map<string, number> {
  const tops = new Map<string, number>();
  const selected = items.findIndex(({ id }) => id === selectedId);
  const pivot = selected < 0 ? -1 : selected;

  let floor = 0;
  items.forEach((item, index) => {
    if (index < pivot) return;
    const top = index === pivot ? item.anchor : Math.max(item.anchor, floor);
    tops.set(item.id, top);
    floor = top + item.height + gap;
  });

  let ceiling = pivot < 0 ? 0 : (tops.get(items[pivot]?.id ?? '') ?? 0);
  for (let index = pivot - 1; index >= 0; index -= 1) {
    const item = items[index];
    if (!item) continue;
    const top = Math.min(item.anchor, ceiling - gap - item.height);
    tops.set(item.id, top);
    ceiling = top;
  }

  // Cards pushed up past the top of the page are brought back, taking the rest down with them.
  const highest = Math.min(0, ...tops.values());
  if (highest < 0) for (const [id, top] of tops) tops.set(id, top - highest);
  return tops;
}
