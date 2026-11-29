import { useEffect, useState } from 'react';

import type { Source } from '@/api/sources';

export const isReady = (source: Source) => source.revision.status === 'ready';

export interface SourceChoice {
  /** Whether the draft will draw on this source. A source that is not ready never is. */
  isChosen: (source: Source) => boolean;
  toggle: (sourceId: string) => void;
  /** What the server is sent: `null` for every source that was read, otherwise exactly the ones chosen. */
  sourceIds: string[] | null;
}

/**
 * Which sources the draft draws on.
 *
 * Every source that was read is chosen until the writer unchecks it, so a
 * source added now is chosen once it has been read. A choice made on an
 * earlier visit names the sources it held; it is turned into the ones left
 * out as soon as the list is known, so that sources added since are chosen.
 */
export function useSourceChoice(sources: readonly Source[], loading: boolean, earlier: readonly string[] | null): SourceChoice {
  const [leftOut, setLeftOut] = useState<ReadonlySet<string>>(new Set());
  const [remembered, setRemembered] = useState(earlier);

  useEffect(() => {
    if (remembered === null || loading) return;
    setLeftOut(new Set(sources.filter(isReady).filter((source) => !remembered.includes(source.id)).map((source) => source.id)));
    setRemembered(null);
  }, [remembered, loading, sources]);

  const isChosen = (source: Source) => isReady(source) && !leftOut.has(source.id);
  const toggle = (sourceId: string) =>
    setLeftOut((current) => {
      const next = new Set(current);
      if (!next.delete(sourceId)) next.add(sourceId);
      return next;
    });

  const ready = sources.filter(isReady);
  const chosen = ready.filter(isChosen).map((source) => source.id);
  const sourceIds = remembered !== null ? [...remembered] : chosen.length === ready.length ? null : chosen;
  return { isChosen, toggle, sourceIds };
}
