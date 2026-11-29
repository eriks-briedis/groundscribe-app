import { useState } from 'react';

import { ApiError } from '@/api/client';
import { sourceDownloadUrl, type Source } from '@/api/sources';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../shared/ConfirmDialog';
import { InlineRename } from '../shared/InlineRename';

import { FilePickerButton } from './FilePickerButton';
import { SourceStatus } from './SourceStatus';
import type { ProjectSources } from './useProjectSources';

export type SourceCommands = Pick<ProjectSources, 'remove' | 'rename' | 'setRole' | 'replace' | 'retry'>;

interface SourceRowProps {
  projectId: string;
  source: Source;
  selected: boolean;
  commands: SourceCommands;
  onSelect: (source: Source) => void;
  /** For an existing draft that is ready: makes it the article. */
  onOpenAsArticle: (source: Source) => void;
}

/** One source: what it is, how reading it went, and what can be done with it. */
export function SourceRow({ projectId, source, selected, commands, onSelect, onOpenAsArticle }: SourceRowProps) {
  const [renaming, setRenaming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { revision, name } = source;
  const isDraft = source.role === 'draft';

  /** The action's own refusal is said under the row it belongs to. */
  const attempt = async (action: () => Promise<void>) => {
    setProblem(null);
    try {
      await action();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
    }
  };

  return (
    <li className={selected ? 'source-row source-row--selected' : 'source-row'}>
      <div className="source-row__about">
        {renaming ? (
          <InlineRename
            title={name}
            label={`Name of ${name}`}
            buttons
            onSave={(next) => commands.rename(source.id, next)}
            onClose={() => setRenaming(false)}
          />
        ) : (
          <button type="button" className="source-row__name source-row__select" aria-current={selected || undefined} onClick={() => onSelect(source)}>
            {name}
          </button>
        )}
        <span className="source-row__role">{isDraft ? 'Existing draft. Not used as evidence.' : 'Source'}</span>
      </div>
      <SourceStatus revision={revision} />
      <div className="source-row__actions">
        {isDraft && revision.status === 'ready' ? (
          <Button variant="outline" size="sm" aria-label={`Open ${name} in the editor as the article`} onClick={() => onOpenAsArticle(source)}>
            Open in the editor as the article
          </Button>
        ) : null}
        <FilePickerButton
          label="Replace"
          accessibleName={`Replace ${name}`}
          variant="quiet"
          size="sm"
          onFiles={([file]) => file && void attempt(() => commands.replace(source.id, file))}
        />
        {revision.status === 'unreadable' || revision.status === 'failed' ? (
          <Button variant="quiet" size="sm" aria-label={`Retry ${name}`} onClick={() => void attempt(() => commands.retry(source.id))}>
            Retry
          </Button>
        ) : null}
        <Button variant="quiet" size="sm" href={sourceDownloadUrl(projectId, source.id, revision.ordinal)} aria-label={`Download original of ${name}`}>
          Download original
        </Button>
        <Button variant="quiet" size="sm" aria-label={`Rename ${name}`} onClick={() => setRenaming(true)}>
          Rename
        </Button>
        <Button
          variant="quiet"
          size="sm"
          aria-label={isDraft ? `Use ${name} as source instead` : `Use ${name} as existing draft`}
          onClick={() => void attempt(() => commands.setRole(source.id, isDraft ? 'source' : 'draft'))}
        >
          {isDraft ? 'Use as source instead' : 'Use as existing draft'}
        </Button>
        <Button variant="quiet" size="sm" aria-label={`Remove ${name}`} onClick={() => setRemoving(true)}>
          Remove
        </Button>
      </div>
      {revision.status === 'ready' && revision.status_detail ? (
        <p className="source-row__note">{revision.status_detail}</p>
      ) : null}
      {problem ? (
        <p className="source-row__problem" role="alert">
          {problem}
        </p>
      ) : null}
      {removing ? (
        <ConfirmDialog
          title="Remove this source?"
          consequence="The file and its earlier revisions are deleted from this project. The article is not changed."
          confirmLabel="Remove source"
          danger
          onConfirm={() => commands.remove(source.id)}
          onClose={() => setRemoving(false)}
        />
      ) : null}
    </li>
  );
}
