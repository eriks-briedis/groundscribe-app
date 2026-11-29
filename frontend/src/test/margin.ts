/** What jsdom has no layout for: how wide the work area is, where each comment's text starts, and how tall a card is. */
import { vi } from 'vitest';

interface Layout {
  /** The width of the area the article is in. */
  area: number;
  /** Where each comment's text starts, from the top of the page. */
  tops: Record<string, number>;
  /** The height of a card in the margin. */
  card?: number;
}

/**
 * Gives the page the layout above. `ResizeObserver` reports the area's width to whoever watches it and
 * answers for every other element with a zero width; marks and cards are measured as the layout says.
 * Undone by `vi.restoreAllMocks` and `vi.unstubAllGlobals`.
 */
export function stubMarginLayout({ area, tops, card = 60 }: Layout): void {
  class Observer {
    constructor(private readonly callback: ResizeObserverCallback) {}
    observe(target: Element): void {
      const width = target.classList.contains('article-frame') ? area : 0;
      this.callback([{ target, contentRect: { width } as DOMRectReadOnly } as ResizeObserverEntry], this as unknown as ResizeObserver);
    }
    unobserve(): void {}
    disconnect(): void {}
  }
  vi.stubGlobal('ResizeObserver', Observer);

  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    const id = this.getAttribute('data-comment-id');
    const top = id !== null && id in tops ? (tops[id] ?? 0) : 0;
    return new DOMRect(0, top, 0, 0);
  });
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('comment-card--margin') ? card : 0;
  });
}
