import { useState } from 'react';

import type { Revision } from '@/api/articles';
import { Badge } from '@/ui/Badge';

import { RelativeTime } from '../shared/RelativeTime';

import { describeRevision, listEntries } from './revisionList';

interface RevisionListProps {
  /** Newest first. */
  revisions: readonly Revision[];
  selected: number;
  onSelect: (revision: Revision) => void;
}

interface RevisionItemProps {
  revision: Revision;
  selected: boolean;
  /** Takes focus when it appears: it replaces the button that was just pressed. */
  focused: boolean;
  onSelect: () => void;
}

function RevisionItem({ revision, selected, focused, onSelect }: RevisionItemProps) {
  const { headline, note } = describeRevision(revision);
  return (
    <li className="revision-list__row">
      <button
        type="button"
        className="revision-item"
        aria-current={selected ? 'true' : undefined}
        autoFocus={focused}
        onClick={onSelect}
      >
        <span className="revision-item__number">rev {revision.ordinal}</span>
        <span className="revision-item__body">
          <span className="revision-item__headline">
            {headline}
            {revision.is_head ? <span className="revision-item__current"> · current</span> : null}
            {revision.name ? (
              <Badge variant="outline" className="revision-item__name">
                {revision.name}
              </Badge>
            ) : null}
          </span>
          {note ? <span className="revision-item__note">{note}</span> : null}
          <span className="revision-item__note">
            <RelativeTime at={revision.created_at} />
          </span>
        </span>
      </button>
    </li>
  );
}

/** The versions of an article, newest first. Autosaves nobody asked for are folded away. */
export function RevisionList({ revisions, selected, onSelect }: RevisionListProps) {
  // Once shown, an autosave stays shown, so the rest of its run does not fold up again around the one that was picked.
  const [revealed, setRevealed] = useState<ReadonlySet<number>>(new Set());
  const [justRevealed, setJustRevealed] = useState<number | null>(null);

  const reveal = (folded: readonly Revision[]) => {
    setRevealed(new Set([...revealed, ...folded.map((revision) => revision.ordinal)]));
    setJustRevealed(folded[0]?.ordinal ?? null);
  };

  return (
    <ol className="revision-list" aria-label="Versions">
      {listEntries(revisions, selected, revealed).map((entry) =>
        entry.type === 'revision' ? (
          <RevisionItem
            key={entry.revision.ordinal}
            revision={entry.revision}
            selected={entry.revision.ordinal === selected}
            focused={entry.revision.ordinal === justRevealed}
            onSelect={() => onSelect(entry.revision)}
          />
        ) : (
          <li key={`autosaves-${entry.revisions[0]?.ordinal}`} className="revision-list__row revision-list__fold">
            <button
              type="button"
              className="revision-list__expand"
              onClick={() => reveal(entry.revisions)}
            >
              Show {entry.revisions.length} earlier {entry.revisions.length === 1 ? 'autosave' : 'autosaves'}
            </button>
          </li>
        ),
      )}
    </ol>
  );
}
