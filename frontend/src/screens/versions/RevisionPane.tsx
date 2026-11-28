import { useMemo, useState } from 'react';

import { diffRevision, type Revision, type StoredDocument } from '@/api/projects';
import { useResource } from '@/app/resource';
import { Editor, EditorErrorBoundary, type DocumentJSON } from '@/editor';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { headingLevels } from './headingLevels';
import { NameRevision } from './NameRevision';
import { RestoreRevision } from './RestoreRevision';
import { RevisionDiffView } from './RevisionDiffView';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;

function words(count: number): string {
  return count === 1 ? '1 word' : `${count} words`;
}

/** The comparison with the current version: what changed, in the article. */
function ComparedBody({ projectId, revision, document }: { projectId: string; revision: Revision; document: StoredDocument }) {
  const diff = useResource(() => diffRevision(projectId, revision.ordinal), [projectId, revision.ordinal]);
  const levels = useMemo(() => headingLevels(document), [document]);

  if (diff.error !== null) {
    return (
      <Banner
        tone="error"
        title="This comparison could not be loaded."
        actions={
          <Button variant="secondary" onClick={diff.reload}>
            Try again
          </Button>
        }
      >
        {diff.error}
      </Banner>
    );
  }
  if (diff.data === null) return <Spinner label="Comparing with the current version" showLabel />;
  const { words_added: added, words_removed: removed } = diff.data.summary;
  return (
    <>
      <p className="revision-pane__summary">
        +{words(added)}, −{words(removed)}
      </p>
      <RevisionDiffView diff={diff.data} levels={levels} />
    </>
  );
}

interface RevisionPaneProps {
  projectId: string;
  revision: Revision;
  head: Revision;
  /** The current article, and the etag it had when the page was loaded. */
  document: StoredDocument;
  etag: string;
  onNamed: (revision: Revision) => void;
  /** Loads everything again, after what is shown has been found to be out of date. */
  onReload: () => void;
}

/** One revision: what it is, what can be done with it, and how it differs from the current one. */
export function RevisionPane({ projectId, revision, head, document, etag, onNamed, onReload }: RevisionPaneProps) {
  const [outOfDate, setOutOfDate] = useState(false);
  const current = revision.is_head;

  return (
    <div className="revision-pane">
      {outOfDate ? (
        <Banner
          tone="warning"
          actions={
            <Button variant="secondary" onClick={onReload}>
              Reload versions
            </Button>
          }
        >
          The article changed while you were here. Check the current version before restoring.
        </Banner>
      ) : null}
      <div className="revision-pane__head">
        <div className="revision-pane__title">
          <strong>{current ? `Revision ${revision.ordinal} is the current version` : `Revision ${revision.ordinal} compared with current`}</strong>
          {current ? null : (
            <span className="revision-pane__note">
              Struck text is in revision {revision.ordinal} only. Tinted text is in the current revision only.
            </span>
          )}
        </div>
        <div className="revision-pane__actions">
          <NameRevision projectId={projectId} revision={revision} onNamed={onNamed} />
          {current ? null : (
            <RestoreRevision projectId={projectId} revision={revision} etag={etag} onConflict={() => setOutOfDate(true)} />
          )}
        </div>
      </div>
      {current ? (
        <EditorErrorBoundary document={asDocument(document)}>
          <Editor ariaLabel={`Revision ${revision.ordinal}, the current version`} initialDocument={asDocument(document)} readOnly />
        </EditorErrorBoundary>
      ) : (
        <>
          <ComparedBody projectId={projectId} revision={revision} document={document} />
          <p className="revision-pane__note">
            Restoring creates revision {head.ordinal + 1} with this text and deletes nothing.
          </p>
        </>
      )}
    </div>
  );
}
