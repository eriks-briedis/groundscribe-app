import { useCallback, useState } from 'react';

/** Where the choice for the left panel is kept between visits: one for the browser, not one for each project. */
export const RAIL_COLLAPSED_KEY = 'groundscribe:rail-collapsed';

/** The same for the side panel on the right, which is folded or open independently of the left one. */
export const SIDE_PANEL_COLLAPSED_KEY = 'groundscribe:side-panel-collapsed';

function storedChoice(key: string): boolean {
  try {
    return globalThis.localStorage?.getItem(key) === 'true';
  } catch {
    // Storage can be blocked; the panel is then open, as it is for somebody who never chose.
    return false;
  }
}

interface RailCollapse {
  collapsed: boolean;
  toggle: () => void;
  /** Opens a folded panel, and keeps the choice as a click on the toggle would. */
  expand: () => void;
}

/** Whether a panel is folded away into its thin rail, remembered by this browser under `key`. */
export function useRailCollapsed(key: string): RailCollapse {
  const [collapsed, setCollapsed] = useState(() => storedChoice(key));

  const choose = useCallback(
    (next: boolean) => {
      setCollapsed(next);
      try {
        globalThis.localStorage?.setItem(key, String(next));
      } catch {
        // A choice that could not be kept is still a choice for this visit.
      }
    },
    [key],
  );
  const toggle = useCallback(() => choose(!collapsed), [choose, collapsed]);
  const expand = useCallback(() => choose(false), [choose]);

  return { collapsed, toggle, expand };
}
