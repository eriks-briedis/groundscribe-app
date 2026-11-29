import type { Claim, ClaimStatus } from '@/api/claims';
import { documentFromJSON, extractAnnotations, type DocumentJSON } from '@/editor';

/** The ids of the claims marked in the document, in the order they are read. */
export function claimsInDocumentOrder(document: DocumentJSON): string[] {
  return extractAnnotations(documentFromJSON(document))
    .filter((annotation) => annotation.kind === 'claim')
    .map((annotation) => annotation.id);
}

/**
 * The next claim in `status` after `current` in reading order, starting again
 * from the top after the last. `null` when no marked claim is in that state.
 */
export function nextClaimInStatus(
  order: readonly string[],
  claims: ReadonlyMap<string, Claim>,
  status: ClaimStatus,
  current: string | null,
): string | null {
  const inStatus = order.filter((id) => claims.get(id)?.state === status);
  const position = current === null ? -1 : order.indexOf(current);
  return inStatus.find((id) => order.indexOf(id) > position) ?? inStatus[0] ?? null;
}
