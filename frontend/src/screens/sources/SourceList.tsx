import type { Source } from '@/api/sources';

import { SourceRow, type SourceCommands } from './SourceRow';
import { UploadRow } from './UploadRow';
import type { ProjectSources } from './useProjectSources';

interface SourceListProps {
  projectId: string;
  sources: ProjectSources;
  selectedId: string | null;
  commands: SourceCommands;
  onSelect: (source: Source) => void;
  onOpenAsArticle: (source: Source) => Promise<void>;
}

/** The sources, then the files still on their way: nothing is drawn for a project with neither. */
export function SourceList({ projectId, sources, selectedId, commands, onSelect, onOpenAsArticle }: SourceListProps) {
  if (sources.sources.length === 0 && sources.uploads.length === 0) return null;
  return (
    <ul className="source-list" aria-label="Sources">
      {sources.sources.map((source) => (
        <SourceRow
          key={source.id}
          projectId={projectId}
          source={source}
          selected={source.id === selectedId}
          commands={commands}
          onSelect={onSelect}
          onOpenAsArticle={onOpenAsArticle}
        />
      ))}
      {sources.uploads.map((upload) => (
        <UploadRow key={upload.id} upload={upload} onTryAgain={sources.tryAgain} onRemove={sources.dismiss} />
      ))}
    </ul>
  );
}
