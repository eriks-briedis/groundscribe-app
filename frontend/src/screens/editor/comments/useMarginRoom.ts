import { useEffect, useState, type RefObject } from 'react';

/** The narrowest the sheet is allowed to get, to make room for the margin: below it the margin is not shown. */
export const SHEET_MIN_PX = 640;
/** The margin column, and the gap between it and the sheet. The same numbers as `.editor__margin` and `.editor__page` in editor.css. */
export const MARGIN_PX = 280;
const MARGIN_GAP_PX = 24;
/** What the canvas keeps free at either side of the page. */
const CANVAS_PADDING_PX = 2 * 32;

/** The width of the work area from which the sheet, the margin and the canvas's padding all fit. */
export const MARGIN_FITS_PX = SHEET_MIN_PX + MARGIN_GAP_PX + MARGIN_PX + CANVAS_PADDING_PX;

/**
 * Whether the work area, measured, is wide enough for the comments to stand beside the sheet.
 *
 * The room that is left depends on the window, on whether the left panel is folded and on the column on the
 * right, so it is asked of the element itself. Unmeasured, there is no room, which is where the comments were
 * before the margin.
 */
export function useMarginRoom(area: RefObject<HTMLElement | null>): boolean {
  const [room, setRoom] = useState(false);

  useEffect(() => {
    const element = area.current;
    if (!element || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(([entry]) => setRoom((entry?.contentRect.width ?? 0) >= MARGIN_FITS_PX));
    observer.observe(element);
    return () => observer.disconnect();
  }, [area]);

  return room;
}
