import { useEffect, useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import type { Source } from '@/api/sources';

import { ConfirmDialog } from '../shared/ConfirmDialog';
import { InlineRename } from '../shared/InlineRename';

import { RemoveSource } from './RemoveSource';
import { SourceActions } from './SourceActions';
import { SourceStatus } from './SourceStatus';
import type { ProjectSources } from './useProjectSources';

export type SourceCommands = Pick<ProjectSources, 'remove' | 'rename' | 'setRole' | 'replace' | 'retry'>;

interface SourceRowProps {
  projectId: string;
  source: Source;
  selected: boolean;
  commands: SourceCommands;
  onSelect: (source: Source) => void;
  /** For an existing draft that is ready: makes it an article; settled once it is opened or the writer gave up. */
  onOpenAsArticle: (source: Source) => Promise<void>;
}

/** One source: what it is, how reading it went, and what can be done with it. */
export function SourceRow({ projectId, source, selected, commands, onSelect, onOpenAsArticle }: SourceRowProps) {
  const [renaming, setRenaming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [usingAsDraft, setUsingAsDraft] = useState(false);
  const [opening, setOpening] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const nameButton = useRef<HTMLButtonElement>(null);
  const wasRenaming = useRef(false);
  const { revision, name } = source;

  // The field that had focus is gone: hand it back to the name it renamed.
  useEffect(() => {
    if (wasRenaming.current && !renaming) nameButton.current?.focus();
    wasRenaming.current = renaming;
  }, [renaming]);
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

  const openAsArticle = async () => {
    setOpening(true);
    try {
      await onOpenAsArticle(source);
    } finally {
      setOpening(false);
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
          <button ref={nameButton} type="button" className="source-row__name source-row__select" aria-current={selected || undefined} onClick={() => onSelect(source)}>
            {name}
          </button>
        )}
        <span className="source-row__role">{isDraft ? 'Existing draft. Not used as evidence.' : 'Source'}</span>
      </div>
      <SourceStatus revision={revision} name={name} />
      <SourceActions
        projectId={projectId}
        source={source}
        commands={commands}
        attempt={attempt}
        onSelect={onSelect}
        onOpenAsArticle={() => void openAsArticle()}
        opening={opening}
        onRename={() => setRenaming(true)}
        onRemove={() => setRemoving(true)}
        onUseAsDraft={() => setUsingAsDraft(true)}
      />
      {revision.status === 'ready' && revision.status_detail ? (
        <p className="source-row__note">{revision.status_detail}</p>
      ) : null}
      {problem ? (
        <p className="source-row__problem" role="alert">
          {problem}
        </p>
      ) : null}
      {removing ? (
        <RemoveSource projectId={projectId} source={source} onConfirm={() => commands.remove(source.id)} onClose={() => setRemoving(false)} />
      ) : null}
      {usingAsDraft ? (
        <ConfirmDialog
          title="Use as an existing draft?"
          consequence="It will no longer count as evidence. Claims linked to it will need checking again."
          confirmLabel="Use as draft"
          onConfirm={() => commands.setRole(source.id, 'draft').then(() => setUsingAsDraft(false))}
          onClose={() => setUsingAsDraft(false)}
        />
      ) : null}
    </li>
  );
}
