import { useState } from 'react';

import { buildPath } from '@/app/router';
import type { Source } from '@/api/sources';
import { Button } from '@/ui/Button';
import { Icon } from '@/ui/Icon';
import { Spinner } from '@/ui/Spinner';

import { FilePickerButton } from '../sources/FilePickerButton';
import { PasteDialog } from '../sources/PasteDialog';
import { selectionSearch } from '../sources/selection';
import { describeBatch } from '../sources/uploadReport';
import type { ProjectSources } from '../sources/useProjectSources';

import { LeavingTextLink, type LeavingSaving } from './LeavingLink';

/** A mark beside a name for a source that is not simply ready; the words are there for screen readers. */
function SourceMark({ source }: { source: Source }) {
  switch (source.revision.status) {
    case 'processing':
      return <Spinner label="Reading…" size={14} />;
    case 'unreadable':
      return <Icon name="warning" size={14} label="Not readable" />;
    case 'failed':
      return <Icon name="warning" size={14} label="Could not be processed" />;
    case 'ready':
      return null;
  }
}

interface SourcesRailProps {
  projectId: string;
  sources: ProjectSources;
  saving: LeavingSaving;
}

/** The project's sources beside the article, and the quick ways to add more without leaving it. */
export function SourcesRail({ projectId, sources, saving }: SourcesRailProps) {
  const [pasting, setPasting] = useState(false);
  const failed = sources.uploads.filter((upload) => upload.error !== null).length;
  const report = describeBatch(sources.batch, failed);
  const none = !sources.loading && sources.error === null && sources.sources.length === 0 && sources.uploads.length === 0;

  return (
    <section className="sources-rail" aria-labelledby="sources-rail-heading">
      <h2 id="sources-rail-heading" className="eyebrow">
        Sources
      </h2>
      {none ? <p className="muted">No sources yet. Drop files anywhere on this page.</p> : null}
      {sources.error !== null ? (
        <>
          <p className="muted">The sources could not be loaded.</p>
          <Button variant="quiet" size="sm" onClick={sources.reload}>
            Try again
          </Button>
        </>
      ) : null}
      <ul className="sources-rail__list">
        {sources.sources.map((source) => (
          <li key={source.id}>
            <LeavingTextLink to={`${buildPath('/projects/:projectId/sources', { projectId })}${selectionSearch(source.id)}`} saving={saving} className="sources-rail__name">
              {source.name}
            </LeavingTextLink>
            <SourceMark source={source} />
          </li>
        ))}
        {sources.uploads.map((upload) => (
          <li key={upload.id}>
            <span className="sources-rail__name">{upload.name}</span>
            {upload.error === null ? (
              <Spinner label="Uploading…" size={14} />
            ) : (
              <>
                <Icon name="warning" size={14} label={`Not added: ${upload.error}`} />
                <span className="sources-rail__failure">
                  <Button variant="quiet" size="sm" aria-label={`Try again with ${upload.name}`} onClick={() => sources.tryAgain(upload.id)}>
                    Try again
                  </Button>
                  <Button variant="quiet" size="sm" aria-label={`Remove ${upload.name}`} onClick={() => sources.dismiss(upload.id)}>
                    Remove
                  </Button>
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
      <div className="sources-rail__actions">
        <FilePickerButton label="Add sources" multiple variant="secondary" size="sm" onFiles={sources.add} />
        <Button variant="quiet" size="sm" onClick={() => setPasting(true)}>
          Paste text
        </Button>
      </div>
      <p role="status" className="sources-rail__report">
        {report}
      </p>
      {pasting ? <PasteDialog onPaste={sources.paste} onClose={() => setPasting(false)} /> : null}
    </section>
  );
}
