import { useEffect, useRef, type RefObject } from 'react';

import { discardClaim, type Claim } from '@/api/claims';
import type { ClaimPlacement, EditorHandle } from '@/editor';

/**
 * Marks the sentences a check proposed in the article, quietly.
 *
 * The marks are a change to the document, which the ordinary autosave sends;
 * the server then reports the claims as attached. A proposal whose text has
 * since changed cannot be placed and is dropped. Each proposal is handed to
 * the editor once, so a slow save cannot place it twice.
 */
export function usePlacedProposals(
  projectId: string,
  editor: RefObject<EditorHandle | null>,
  pending: readonly Claim[],
  refresh: () => Promise<void>,
): void {
  const handed = useRef(new Set<string>());

  useEffect(() => {
    const handle = editor.current;
    if (!handle) return;
    const placements: ClaimPlacement[] = [];
    for (const { id, pending_anchor: anchor } of pending) {
      if (anchor === null || handed.current.has(id)) continue;
      handed.current.add(id);
      placements.push({ claimId: id, anchor: { blockId: anchor.block_id, start: anchor.start, end: anchor.end, quote: anchor.quote } });
    }
    if (placements.length === 0) return;

    const { stale } = handle.applyClaims(placements);
    if (stale.length === 0) return;
    // A proposal that cannot be dropped stays on the server, and is offered again next time the article opens.
    void Promise.allSettled(stale.map((id) => discardClaim(projectId, id))).then(refresh);
  }, [projectId, editor, pending, refresh]);
}
