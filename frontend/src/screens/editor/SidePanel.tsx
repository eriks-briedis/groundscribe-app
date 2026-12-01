import { useEffect, useRef, type ReactNode } from 'react';

import { IconButton } from '@/ui/IconButton';
import type { IconName } from '@/ui/Icon';
import { Tabs } from '@/ui/Tabs';

import type { RailCollapse } from './EditorRail';

export type SideTab = 'evidence' | 'comments' | 'review';

interface SidePanelProps {
  tab: SideTab;
  onTab: (tab: SideTab) => void;
  commentCount: number;
  /** The notes of the editor that wait for a decision; `null` while a review is being written, which replaces them. */
  reviewCount: number | null;
  evidence: ReactNode;
  /** The tables copied from sources, which the evidence tab lists under the evidence of the claim. */
  tables: ReactNode;
  comments: ReactNode;
  review: ReactNode;
  collapse: RailCollapse;
  /** A button of the folded rail was pressed: the panel is to open on this tab. */
  onOpen: (tab: SideTab) => void;
}

/** The button of the folded rail for a side that has a count, which is drawn over it. */
function CountedButton({ icon, name, count, onClick }: { icon: IconName; name: string; count: number; onClick: () => void }) {
  return (
    <span className="side-panel__rail-item">
      <IconButton icon={icon} label={count > 0 ? `${name}, ${count}` : name} size="md" onClick={onClick} />
      {count > 0 ? (
        <span className="side-panel__count" aria-hidden="true">
          {count}
        </span>
      ) : null}
    </span>
  );
}

/** What the folded panel keeps: a way to each side, the comments and the review with their counts. */
function FoldedButtons({ commentCount, reviewCount, onOpen }: Pick<SidePanelProps, 'commentCount' | 'reviewCount' | 'onOpen'>) {
  return (
    <>
      <IconButton icon="link" label="Evidence" size="md" onClick={() => onOpen('evidence')} />
      <CountedButton icon="comment" name="Comments" count={commentCount} onClick={() => onOpen('comments')} />
      <CountedButton icon="review" name="Review" count={reviewCount ?? 0} onClick={() => onOpen('review')} />
    </>
  );
}

/** The column beside the article: the evidence of the selected claim, the comments, and the editor's review; or, folded away, a thin rail. */
export function SidePanel({ tab, onTab, commentCount, reviewCount, evidence, tables, comments, review, collapse, onOpen }: SidePanelProps) {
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
        <FoldedButtons commentCount={commentCount} reviewCount={reviewCount} onOpen={open} />
      ) : (
        <Tabs
          label="Side panel"
          value={tab}
          onChange={onTab}
          tabs={[
            {
              id: 'evidence',
              label: 'Evidence',
              panel: (
                <>
                  {evidence}
                  {tables}
                </>
              ),
            },
            { id: 'comments', label: `Comments · ${commentCount}`, panel: comments },
            { id: 'review', label: reviewCount === null ? 'Review' : `Review · ${reviewCount}`, panel: review },
          ]}
        />
      )}
    </section>
  );
}
