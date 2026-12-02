/** The brief that was typed and not sent, kept for this tab so that leaving the screen does not lose it. */
import type { DraftBrief } from '@/api/draft';

const key = (articleId: string) => `groundscribe:brief:${articleId}`;

const isText = (value: unknown) => value === null || typeof value === 'string';

function isBrief(value: unknown): value is DraftBrief {
  if (typeof value !== 'object' || value === null) return false;
  const brief = value as Record<string, unknown>;
  const ids = brief.source_ids;
  return (
    isText(brief.pointers) &&
    isText(brief.notes) &&
    isText(brief.reader) &&
    isText(brief.voice) &&
    (brief.length === 'short' || brief.length === 'medium' || brief.length === 'long') &&
    (ids === null || (Array.isArray(ids) && ids.every((id) => typeof id === 'string')))
  );
}

/** What was typed before and not sent, or `null`. */
export function readUnsentBrief(articleId: string): DraftBrief | null {
  try {
    const stored = sessionStorage.getItem(key(articleId));
    const parsed: unknown = stored === null ? null : JSON.parse(stored);
    return isBrief(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

/** A browser that refuses storage only loses the convenience. */
export function keepUnsentBrief(articleId: string, brief: DraftBrief): void {
  try {
    sessionStorage.setItem(key(articleId), JSON.stringify(brief));
  } catch {
    // The brief stays on screen.
  }
}

export function forgetUnsentBrief(articleId: string): void {
  try {
    sessionStorage.removeItem(key(articleId));
  } catch {
    // Nothing was kept.
  }
}
