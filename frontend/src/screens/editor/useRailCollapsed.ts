import { useCallback, useState } from 'react';

/** Where the choice is kept between visits: one for the browser, not one for each project. */
export const RAIL_COLLAPSED_KEY = 'groundscribe:rail-collapsed';

function storedChoice(): boolean {
  try {
    return globalThis.localStorage?.getItem(RAIL_COLLAPSED_KEY) === 'true';
  } catch {
    // Storage can be blocked; the rail is then open, as it is for somebody who never chose.
    return false;
  }
}

interface RailCollapse {
  collapsed: boolean;
  toggle: () => void;
}

/** Whether the left panel is folded away into its thin rail, remembered by this browser. */
export function useRailCollapsed(): RailCollapse {
  const [collapsed, setCollapsed] = useState(storedChoice);

  const toggle = useCallback(() => {
    setCollapsed(!collapsed);
    try {
      globalThis.localStorage?.setItem(RAIL_COLLAPSED_KEY, String(!collapsed));
    } catch {
      // A choice that could not be kept is still a choice for this visit.
    }
  }, [collapsed]);

  return { collapsed, toggle };
}
