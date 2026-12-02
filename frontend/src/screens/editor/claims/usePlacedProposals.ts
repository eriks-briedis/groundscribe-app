import { useEffect, useRef, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { discardClaim, type Claim } from '@/api/claims';
import type { ClaimPlacement, EditorHandle } from '@/editor';

import type { SaveStatus } from '../documentSaver';

import { claimsInDocumentOrder } from './documentOrder';
import { usePageVisible } from './usePageVisible';

/**
 * Marks the sentences a check proposed in the article, quietly.
 *
 * The marks are a change to the document, which the ordinary autosave sends;
 * the server then reports the claims as attached. Only the tab in front does
 * it, and only while its text is saved, so two tabs of one article do not
 * both mark the same sentence and the second one's save is not refused. A tab
 * that comes to the front reads the list again first. A proposal whose text
 * has since changed cannot be placed and is dropped; one the article already
 * marks is left alone. Each proposal is handed to the editor once, so a slow
 * save cannot place it twice.
 */
export function usePlacedProposals(
  article: ArticleRef,
  editor: RefObject<EditorHandle | null>,
  pending: readonly Claim[],
  refresh: () => Promise<void>,
  status: SaveStatus,
): void {
  const handed = useRef(new Set<string>());
  const visible = usePageVisible();
  const wasVisible = useRef(visible);

  useEffect(() => {
    if (visible && !wasVisible.current) void refresh();
    wasVisible.current = visible;
  }, [visible, refresh]);

  useEffect(() => {
    const handle = editor.current;
    if (!handle || !visible || status !== 'saved') return;
    const marked = new Set(claimsInDocumentOrder(handle.getDocument()));
    const placements: ClaimPlacement[] = [];
    for (const { id, pending_anchor: anchor } of pending) {
      if (anchor === null || handed.current.has(id)) continue;
      handed.current.add(id);
      if (marked.has(id)) continue;
      placements.push({ claimId: id, anchor: { blockId: anchor.block_id, start: anchor.start, end: anchor.end, quote: anchor.quote } });
    }
    if (placements.length === 0) return;

    const { stale } = handle.applyClaims(placements);
    if (stale.length === 0) return;
    // A proposal that cannot be dropped stays on the server, and is offered again next time the article opens.
    void Promise.allSettled(stale.map((id) => discardClaim(article, id))).then(refresh);
  }, [article, editor, pending, refresh, visible, status]);
}
