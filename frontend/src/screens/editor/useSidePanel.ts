import { useCallback, useEffect, useState } from 'react';

import type { SideTab } from './SidePanel';

interface SidePanelState {
  tab: SideTab;
  setTab: (tab: SideTab) => void;
  /** Where there is no room for a column, the comments are shown in a dialog while this is set. */
  commentsOpen: boolean;
  showComments: () => void;
  closeComments: () => void;
}

/** Which side of the panel is showing: a claim that is chosen brings up its evidence, and the comments come up when asked for. */
export function useSidePanel(selectedClaimId: string | null): SidePanelState {
  const [tab, setTab] = useState<SideTab>('evidence');
  const [commentsOpen, setCommentsOpen] = useState(false);

  useEffect(() => {
    if (selectedClaimId === null) return;
    setTab('evidence');
    setCommentsOpen(false);
  }, [selectedClaimId]);

  const showComments = useCallback(() => {
    setTab('comments');
    setCommentsOpen(true);
  }, []);
  const closeComments = useCallback(() => setCommentsOpen(false), []);

  return { tab, setTab, commentsOpen, showComments, closeComments };
}
