import type { Claim } from '@/api/claims';

import { locatorInWords } from '../sources/describe';

/**
 * The footnote for each claim whose link can be followed: where to look, in
 * the words the writer sees in the evidence panel. A claim is footnoted only
 * while it is evidence-linked, by its first link that is not out of date and
 * that supports it or was cited by the writer.
 */
export function footnotesFor(claims: readonly Claim[]): Record<string, string> {
  const notes: Record<string, string> = {};
  for (const claim of claims) {
    if (!claim.attached || claim.state !== 'evidence_linked') continue;
    const link = claim.evidence.find((each) => !each.stale && each.stance !== 'contradicts');
    if (link) notes[claim.id] = `${link.source.name}, revision ${link.source_revision_ordinal}, ${locatorInWords(link.locator)}`;
  }
  return notes;
}
