import { useRef } from 'react';

import { sourceDownloadUrl, type Source } from '@/api/sources';
import { Button } from '@/ui/Button';
import { Menu, type MenuItem } from '@/ui/Menu';

import { FileInput } from './FilePickerButton';
import type { SourceCommands } from './SourceRow';

interface SourceActionsProps {
  projectId: string;
  source: Source;
  commands: Pick<SourceCommands, 'replace' | 'retry' | 'setRole'>;
  /** Runs an action that may be refused, and says the refusal under the row. */
  attempt: (action: () => Promise<void>) => Promise<void>;
  onSelect: (source: Source) => void;
  /** For an existing draft that is ready: makes it an article. */
  onOpenAsArticle: (source: Source) => void;
  /** The draft is being opened as an article. */
  opening: boolean;
  onRename: () => void;
  onRemove: () => void;
  /** Asks first: a draft is never evidence. */
  onUseAsDraft: () => void;
}

/**
 * What can be done with one source: the action that fits how reading it went,
 * in sight, and everything else in a menu.
 */
export function SourceActions({ projectId, source, commands, attempt, onSelect, onOpenAsArticle, opening, onRename, onRemove, onUseAsDraft }: SourceActionsProps) {
  const picker = useRef<HTMLInputElement>(null);
  const { name, revision } = source;
  const isDraft = source.role === 'draft';
  const openPicker = () => picker.current?.click();

  const items: MenuItem[] = [
    { id: 'rename', label: 'Rename', onSelect: onRename },
    ...(revision.status === 'unreadable' ? [] : [{ id: 'replace', label: 'Replace file', onSelect: openPicker }]),
    { id: 'download', label: 'Download original', href: sourceDownloadUrl(projectId, source.id, revision.ordinal) },
    isDraft
      ? { id: 'role', label: 'Use as source instead', onSelect: () => void attempt(() => commands.setRole(source.id, 'source')) }
      : { id: 'role', label: 'Use as existing draft', onSelect: onUseAsDraft },
    { id: 'remove', label: 'Remove', onSelect: onRemove, danger: true },
  ];

  return (
    <div className="source-row__actions">
      {revision.status === 'failed' ? (
        <Button variant="outline" size="sm" aria-label={`Retry ${name}`} onClick={() => void attempt(() => commands.retry(source.id))}>
          Retry
        </Button>
      ) : null}
      {revision.status === 'unreadable' ? (
        <Button variant="outline" size="sm" aria-label={`Replace file for ${name}`} onClick={openPicker}>
          Replace file
        </Button>
      ) : null}
      {revision.status === 'ready' && isDraft ? (
        <Button variant="outline" size="sm" aria-label={`Open ${name} in the editor as an article`} aria-disabled={opening} onClick={() => onOpenAsArticle(source)}>
          {opening ? 'Opening…' : 'Open in the editor as an article'}
        </Button>
      ) : null}
      {revision.status === 'ready' && !isDraft ? (
        <Button variant="quiet" size="sm" aria-label={`Read ${name}`} onClick={() => onSelect(source)}>
          Read
        </Button>
      ) : null}
      <Menu label={`More actions for ${name}`} items={items} />
      <FileInput onFiles={([file]) => file && void attempt(() => commands.replace(source.id, file))} ref={picker} />
    </div>
  );
}
