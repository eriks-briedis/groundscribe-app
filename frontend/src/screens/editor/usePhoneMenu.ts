import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react';

import type { MenuItem } from '@/ui/Menu';

export interface PhoneMenu {
  /** What the editor adds to the header's menu on a phone, where the rail and the side column are not on the page. */
  items: readonly MenuItem[];
  /** The file input behind "Add sources". */
  picker: RefObject<HTMLInputElement | null>;
  pasting: boolean;
  stopPasting: () => void;
  railOpen: boolean;
  closeRail: () => void;
}

interface Inputs {
  commentCount: number;
  showComments: () => void;
  /** A claim chosen from the sheet opens its evidence in the sheet's place. */
  selectedClaimId: string | null;
}

/** The sources, the comments and the claims, as the menu's items and the state of what they open. */
export function usePhoneMenu({ commentCount, showComments, selectedClaimId }: Inputs): PhoneMenu {
  const picker = useRef<HTMLInputElement>(null);
  const [pasting, setPasting] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  const stopPasting = useCallback(() => setPasting(false), []);
  const closeRail = useCallback(() => setRailOpen(false), []);

  useEffect(() => {
    if (selectedClaimId !== null) setRailOpen(false);
  }, [selectedClaimId]);

  const items = useMemo<MenuItem[]>(
    () => [
      { id: 'add-sources', label: 'Add sources', onSelect: () => picker.current?.click() },
      { id: 'paste-text', label: 'Paste text', onSelect: () => setPasting(true) },
      { id: 'comments', label: `Comments · ${commentCount}`, onSelect: showComments },
      { id: 'claims-and-sources', label: 'Claims and sources', onSelect: () => setRailOpen(true) },
    ],
    [commentCount, showComments],
  );

  return { items, picker, pasting, stopPasting, railOpen, closeRail };
}
