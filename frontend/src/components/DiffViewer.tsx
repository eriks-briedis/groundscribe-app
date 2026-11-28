import './components.css';

export interface DiffLine {
  kind: 'added' | 'removed' | 'context';
  text: string;
}

export interface Diff {
  added: number;
  removed: number;
  lines: readonly DiffLine[];
}

export interface DiffViewerProps {
  diff: Diff | null | undefined;
}

const MARKER: Record<DiffLine['kind'], string> = { added: '+', removed: '−', context: ' ' };
const SPOKEN: Record<DiffLine['kind'], string> = { added: 'Added: ', removed: 'Removed: ', context: '' };

/**
 * A line diff between two versions.
 *
 * The diff arrives computed from the stored texts. Nothing is recomputed here,
 * so the viewer cannot disagree with the server about what changed.
 */
export function DiffViewer({ diff }: DiffViewerProps) {
  if (!diff || diff.lines.length === 0) {
    return <p className="diff diff--empty">No earlier version to compare against.</p>;
  }

  return (
    <div className="diff">
      <p className="diff__summary" data-testid="diff-summary">
        <span className="diff__added">+{diff.added}</span>{' '}
        <span className="diff__removed">−{diff.removed}</span> lines
      </p>
      <ol className="diff__lines">
        {diff.lines.map((line, index) => (
          // Identical lines are distinct entries, so position is the identity.
          <li key={index} data-kind={line.kind} className={`diff__line diff__line--${line.kind}`}>
            <span className="diff__marker" aria-hidden="true">
              {MARKER[line.kind]}
            </span>
            <span className="visually-hidden">{SPOKEN[line.kind]}</span>
            <span className="diff__text">{line.text}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
