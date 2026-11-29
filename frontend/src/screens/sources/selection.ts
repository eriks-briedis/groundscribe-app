import type { Source } from '@/api/sources';

/** What the address says is shown in the viewer: `?source=<id>&rev=<ordinal>&at=<passage>`. */
interface Selection {
  sourceId: string | null;
  revision: number | null;
  at: number | null;
}

function whole(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value)) return null;
  return Number(value);
}

export function readSelection(search: string): Selection {
  const params = new URLSearchParams(search);
  return { sourceId: params.get('source'), revision: whole(params.get('rev')), at: whole(params.get('at')) };
}

/** The address for a source, and for one of its revisions or passages. */
export function selectionSearch(sourceId: string, revision?: number, at?: number): string {
  const params = new URLSearchParams({ source: sourceId });
  if (revision !== undefined) params.set('rev', String(revision));
  if (at !== undefined) params.set('at', String(at));
  return `?${params.toString()}`;
}

/** The source the address names, or else the first one that has been read: the text is what the viewer is for. */
export function selectedSource(sources: readonly Source[], selection: Selection): Source | null {
  const named = sources.find((source) => source.id === selection.sourceId);
  return named ?? sources.find((source) => source.revision.status === 'ready') ?? sources[0] ?? null;
}
