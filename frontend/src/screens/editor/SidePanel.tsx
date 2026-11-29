import type { ReactNode } from 'react';

import { Tabs } from '@/ui/Tabs';

export type SideTab = 'evidence' | 'comments';

interface SidePanelProps {
  tab: SideTab;
  onTab: (tab: SideTab) => void;
  commentCount: number;
  evidence: ReactNode;
  comments: ReactNode;
}

/** The column beside the article: the evidence of the selected claim, and the comments. */
export function SidePanel({ tab, onTab, commentCount, evidence, comments }: SidePanelProps) {
  return (
    <section className="side-panel" aria-label="Review">
      <Tabs
        label="Side panel"
        value={tab}
        onChange={onTab}
        tabs={[
          { id: 'evidence', label: 'Evidence', panel: evidence },
          { id: 'comments', label: `Comments · ${commentCount}`, panel: comments },
        ]}
      />
    </section>
  );
}
