import { useEffect, useRef, type KeyboardEvent } from 'react';

import type { ArticleRef } from '@/api/articles';
import type { Claim } from '@/api/claims';
import { IconButton } from '@/ui/IconButton';

import { EvidenceContent } from './EvidenceContent';
import type { ArticleClaimsState } from './useArticleClaims';

interface EvidencePanelProps {
  article: ArticleRef;
  claim: Claim;
  claims: ArticleClaimsState;
  onClose: () => void;
  /** The claim was opened from the keyboard: the panel takes the focus, so that what it says is read and its buttons are next. */
  takeFocus?: boolean;
  /** The panel has taken the focus that was asked for. */
  onFocused?: () => void;
}

/** The column beside the article for the selected claim; Escape closes it while focus is inside. */
export function EvidencePanel({ article, claim, claims, onClose, takeFocus = false, onFocused }: EvidencePanelProps) {
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!takeFocus) return;
    panel.current?.focus();
    onFocused?.();
  }, [takeFocus, onFocused]);

  const closeOnEscape = (event: KeyboardEvent) => {
    if (event.key === 'Escape') onClose();
  };

  return (
    <aside ref={panel} className="evidence-panel" aria-label="Evidence" tabIndex={-1} onKeyDown={closeOnEscape}>
      <header className="evidence-panel__head">
        <h2>Evidence</h2>
        <IconButton icon="close" label="Close evidence" onClick={onClose} />
      </header>
      <EvidenceContent key={claim.id} article={article} claim={claim} claims={claims} />
    </aside>
  );
}
