import { useEffect, useRef, type ReactNode } from 'react';

import { IconButton } from '@/ui/IconButton';
import { Tabs } from '@/ui/Tabs';

import type { RailCollapse } from './EditorRail';

export type SideTab = 'evidence' | 'comments';

interface SidePanelProps {
  tab: SideTab;
  onTab: (tab: SideTab) => void;
  commentCount: number;
  evidence: ReactNode;
  comments: ReactNode;
  collapse: RailCollapse;
  /** A button of the folded rail was pressed: the panel is to open on this tab. */
  onOpen: (tab: SideTab) => void;
}

/** What the folded panel keeps: a way to each side, the comments with their count. */
function FoldedButtons({ commentCount, onOpen }: Pick<SidePanelProps, 'commentCount' | 'onOpen'>) {
  const comments = commentCount > 0 ? `Comments, ${commentCount}` : 'Comments';
  return (
    <>
      <IconButton icon="link" label="Evidence" size="md" onClick={() => onOpen('evidence')} />
      <span className="side-panel__rail-item">
        <IconButton icon="comment" label={comments} size="md" onClick={() => onOpen('comments')} />
        {commentCount > 0 ? (
          <span className="side-panel__count" aria-hidden="true">
            {commentCount}
          </span>
        ) : null}
      </span>
    </>
  );
}

/** The column beside the article: the evidence of the selected claim, and the comments; or, folded away, a thin rail. */
export function SidePanel({ tab, onTab, commentCount, evidence, comments, collapse, onOpen }: SidePanelProps) {
  const folded = collapse.collapsed;
  const panel = useRef<HTMLElement>(null);
  const opening = useRef(false);

  // A button of the rail is gone once the panel is open, so the keyboard goes to the tab it opened.
  useEffect(() => {
    if (folded || !opening.current) return;
    opening.current = false;
    panel.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus();
  }, [folded]);

  const open = (next: SideTab) => {
    opening.current = true;
    onOpen(next);
  };

  return (
    <section ref={panel} className={folded ? 'side-panel side-panel--folded' : 'side-panel'} aria-label="Review">
      {/* The same button in both states, so that the keyboard stays where it was when the panel changes shape. */}
      <IconButton
        icon={folded ? 'panel-expand' : 'panel-collapse'}
        label={folded ? 'Expand evidence and comments' : 'Collapse evidence and comments'}
        aria-expanded={!folded}
        size="md"
        className="side-panel__toggle"
        onClick={collapse.toggle}
      />
      {folded ? (
        <FoldedButtons commentCount={commentCount} onOpen={open} />
      ) : (
        <Tabs
          label="Side panel"
          value={tab}
          onChange={onTab}
          tabs={[
            { id: 'evidence', label: 'Evidence', panel: evidence },
            { id: 'comments', label: `Comments · ${commentCount}`, panel: comments },
          ]}
        />
      )}
    </section>
  );
}
