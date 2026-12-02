import type { Revision, RevisionKind } from '@/api/articles';

const DESCRIPTION: Record<RevisionKind, string> = {
  created: 'Article created',
  autosave: 'Autosaved',
  saved: 'Saved by you',
  restored: 'Restored an earlier version',
  model_draft: 'Draft written by the model',
  model_edit: 'Edits by the model',
};

/** What the first version of an article was stored as before projects held several articles: it says the same as the headline. */
const FORMER_CREATED_SUMMARY = 'Project created';

interface RevisionDescription {
  /** What the revision is, in one line. */
  headline: string;
  /** What the revision says about itself, under the headline. */
  note: string | null;
}

/**
 * What a revision's own summary says replaces the stock line only where the
 * stock line is a guess: a restore. Elsewhere it is added under the line,
 * unless it only repeats it.
 */
export function describeRevision({ kind, summary }: Pick<Revision, 'kind' | 'summary'>): RevisionDescription {
  if (kind === 'restored' && summary) return { headline: summary, note: null };
  const headline = DESCRIPTION[kind];
  const repeats = summary === headline || (kind === 'created' && summary === FORMER_CREATED_SUMMARY);
  return { headline, note: summary && !repeats ? summary : null };
}

/** An item of the list: a revision, or a run of autosaves folded into one button. */
type ListEntry =
  | { type: 'revision'; revision: Revision }
  | { type: 'autosaves'; revisions: readonly Revision[] };

/** A bare autosave is the only revision nobody will look for. */
function isFoldable(revision: Revision, selected: number, revealed: ReadonlySet<number>): boolean {
  return (
    revision.kind === 'autosave' &&
    revision.name === null &&
    !revision.is_head &&
    revision.ordinal !== selected &&
    !revealed.has(revision.ordinal)
  );
}

/**
 * The list as it is shown, newest first. Consecutive autosaves with no name
 * fold into one entry, except the current one, the selected one and those the
 * person has already asked to see.
 */
export function listEntries(
  revisions: readonly Revision[],
  selected: number,
  revealed: ReadonlySet<number>,
): ListEntry[] {
  const entries: ListEntry[] = [];
  for (const revision of revisions) {
    const last = entries.at(-1);
    if (!isFoldable(revision, selected, revealed)) {
      entries.push({ type: 'revision', revision });
    } else if (last?.type === 'autosaves') {
      entries[entries.length - 1] = { type: 'autosaves', revisions: [...last.revisions, revision] };
    } else {
      entries.push({ type: 'autosaves', revisions: [revision] });
    }
  }
  return entries;
}

/** The newest revision that is not the current one; an article with only one revision opens on it. */
function defaultRevision(revisions: readonly Revision[]): Revision | null {
  return revisions.find((revision) => !revision.is_head) ?? revisions[0] ?? null;
}

/** The revision the address asks for (`?rev=N`), or the default when it asks for none that exists. */
export function selectedRevision(revisions: readonly Revision[], search: string): Revision | null {
  const asked = Number(new URLSearchParams(search).get('rev'));
  return revisions.find((revision) => revision.ordinal === asked) ?? defaultRevision(revisions);
}
