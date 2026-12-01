import type { Ref } from 'react';

import { getSource, listSourceChanges, type Source, type SourceRevision } from '@/api/sources';
import { listSourceTables } from '@/api/tables';
import { useResource } from '@/app/resource';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Select } from '@/ui/Select';
import { Spinner } from '@/ui/Spinner';

import { RelativeTime } from '../shared/RelativeTime';
import { mayHaveTables } from '../tables/sourcesWithTables';

import { PassageList } from './PassageList';
import { usePassages } from './usePassages';

interface SourceViewerProps {
  projectId: string;
  source: Source;
  /** The revision to show; the current one when not given. */
  revision: number | null;
  /** A passage to mark and scroll to. */
  at: number | null;
  onSelectRevision: (ordinal: number) => void;
  /** Given where a table of the source can be put in the article: the viewer then offers it. Receives the table's place among the source's. */
  onInsertTable?: (tableIndex: number) => void;
  /** Given when the viewer sits under the list: goes back up to it. */
  onBack?: (() => void) | null;
  ref?: Ref<HTMLElement>;
}

function replaced(times: number): string {
  return `Replaced ${times === 1 ? 'once' : `${times} times`} since upload; earlier revisions are kept.`;
}

/** Where the original came from, as whoever added it stated it. It is text only: it was never fetched and may be a file path. */
function Origin({ origin, revision }: { origin: string; revision: SourceRevision | undefined }) {
  return (
    <dl className="viewer__origin">
      <div>
        <dt>From</dt>
        <dd className="viewer__origin-value">{origin}</dd>
      </div>
      {revision?.origin_revision ? (
        <div>
          <dt>Revision</dt>
          <dd className="viewer__origin-value">{revision.origin_revision}</dd>
        </div>
      ) : null}
      {revision?.origin_author ? (
        <div>
          <dt>Author</dt>
          <dd>{revision.origin_author}</dd>
        </div>
      ) : null}
      {revision?.origin_recorded_at ? (
        <div>
          <dt>Recorded</dt>
          <dd>
            <RelativeTime at={revision.origin_recorded_at} />
          </dd>
        </div>
      ) : null}
    </dl>
  );
}

function ChangeNote({ count }: { count: number }) {
  if (count === 0) return null;
  return <p className="viewer__note">{count === 1 ? '1 passage changed in this revision.' : `${count} passages changed in this revision.`}</p>;
}

const rowsOf = (count: number) => `${count.toLocaleString('en')} ${count === 1 ? 'row' : 'rows'}`;

/** The tables of the source's current revision, each with the way to build a table of the article from it. */
function TablesToInsert({ projectId, source, onInsert }: { projectId: string; source: Source; onInsert: (tableIndex: number) => void }) {
  const found = useResource(
    () => (mayHaveTables(source) ? listSourceTables(projectId, source.id) : Promise.resolve([])),
    [projectId, source.id, source.revision.ordinal, source.revision.status],
  );
  const tables = found.data ?? [];
  if (tables.length === 0) return null;

  return (
    <ul className="viewer__tables" aria-label="Tables in this source">
      {tables.map((table) => (
        <li key={table.index} className="viewer__table">
          <span>{tables.length === 1 ? `A table of ${rowsOf(table.row_count)}.` : `${table.label}, ${rowsOf(table.row_count)}.`}</span>
          <Button variant="secondary" size="sm" aria-label={tables.length === 1 ? undefined : `Insert as table: ${table.label}`} onClick={() => onInsert(table.index)}>
            Insert as table
          </Button>
        </li>
      ))}
    </ul>
  );
}

/** The text of a ready revision, with the passages that changed since the revision before it marked. */
function ReadText({ projectId, source, revision, at }: { projectId: string; source: Source; revision: number; at: number | null }) {
  const passages = usePassages(projectId, source.id, revision, at);
  // A revision with nothing before it, or a comparison the server cannot make, simply has nothing to mark.
  const changes = useResource(
    () => (revision > 1 ? listSourceChanges(projectId, source.id, revision) : Promise.resolve(null)),
    [projectId, source.id, revision],
  );
  const added = changes.data?.added ?? [];

  return (
    <>
      <ChangeNote count={added.length} />
      {passages.error !== null ? (
        <Banner
          tone="error"
          title="The text could not be loaded."
          actions={
            <Button variant="secondary" onClick={passages.reload}>
              Try again
            </Button>
          }
        >
          {passages.error}
        </Banner>
      ) : null}
      {passages.earlier ? (
        <div className="viewer__more">
          <Button variant="secondary" onClick={passages.earlier}>
            Show earlier
          </Button>
        </div>
      ) : null}
      <PassageList segments={passages.segments} changed={new Set(added)} current={at} />
      {passages.loading ? <Spinner label="Loading the text" showLabel /> : null}
      {passages.more ? (
        <div className="viewer__more">
          <Button variant="secondary" onClick={passages.more}>
            Show more
          </Button>
        </div>
      ) : null}
    </>
  );
}

function Body({ projectId, source, revision, at }: { projectId: string; source: Source; revision: SourceRevision; at: number | null }) {
  if (revision.status === 'processing') return <Spinner label="Reading this file…" showLabel />;
  if (revision.status !== 'ready') {
    return (
      <div className="viewer__note">
        {revision.status_detail ? <p>{revision.status_detail}</p> : null}
        <p>The original is kept. You can download it.</p>
      </div>
    );
  }
  return <ReadText projectId={projectId} source={source} revision={revision.ordinal} at={at} />;
}

/** The text of the selected source, as it was read: every passage with where it came from. */
export function SourceViewer({ projectId, source, revision, at, onSelectRevision, onInsertTable, onBack = null, ref }: SourceViewerProps) {
  // The detail is fetched again when the file is replaced or its reading ends, so the list of revisions is never behind.
  const detail = useResource(
    () => getSource(projectId, source.id),
    [projectId, source.id, source.revision.ordinal, source.revision.status],
  );
  // The list's own copy of the current revision is newer than a detail that is still being fetched again.
  const revisions = (detail.data?.revisions ?? [source.revision]).map((entry) =>
    entry.ordinal === source.revision.ordinal ? source.revision : entry,
  );
  const ordinal = revision ?? source.revision.ordinal;
  const shown = revisions.find((entry) => entry.ordinal === ordinal);

  return (
    <aside ref={ref} tabIndex={-1} className="viewer card" aria-label="Text of the selected source">
      <div className="viewer__head">
        {onBack ? (
          <Button className="viewer__back" variant="quiet" size="sm" onClick={onBack}>
            Back to the list
          </Button>
        ) : null}
        <span className="viewer__name">{source.name}</span>
        <span className="viewer__meta">
          Original text, revision {ordinal}.
          {revisions.length > 1 ? (
            <Select
              className="viewer__revision"
              size="md"
              label={<span className="visually-hidden">Revision</span>}
              value={String(ordinal)}
              onChange={(event) => onSelectRevision(Number(event.target.value))}
              options={revisions.map((entry) => ({
                value: String(entry.ordinal),
                label: `Revision ${entry.ordinal}${entry.ordinal === source.revision.ordinal ? ' (current)' : ''}`,
              }))}
            />
          ) : null}
        </span>
        {revisions.length > 1 ? <span className="viewer__meta">{replaced(revisions.length - 1)}</span> : null}
        {source.origin ? <Origin origin={source.origin} revision={shown} /> : null}
        {onInsertTable ? <TablesToInsert projectId={projectId} source={source} onInsert={onInsertTable} /> : null}
      </div>
      <div className="viewer__body">
        {shown ? (
          <Body key={`${source.id}-${ordinal}`} projectId={projectId} source={source} revision={shown} at={at} />
        ) : detail.loading ? (
          <Spinner label="Loading the revision" showLabel />
        ) : (
          <p className="viewer__note">This revision could not be found.</p>
        )}
      </div>
      <p className="viewer__foot">Every passage keeps its location: file, revision, and line, page or cell.</p>
    </aside>
  );
}
