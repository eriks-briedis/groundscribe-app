import type { ClaimEvent } from '@/api/claims';

/** What happened to the claim, oldest first, one sentence each, with the draft revision it happened at. */
export function ClaimHistory({ events }: { events: readonly ClaimEvent[] | null }) {
  return (
    <section className="claim-history" aria-labelledby="claim-history-heading">
      <h3 id="claim-history-heading" className="eyebrow">
        History
      </h3>
      <ol>
        {(events ?? []).map((event) => (
          <li key={event.sequence}>
            <span className="mono claim-history__revision">{event.revision_ordinal === null ? '—' : `rev ${event.revision_ordinal}`}</span>
            <span>{event.summary}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
