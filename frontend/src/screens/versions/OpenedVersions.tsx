import { useMemo, useState } from 'react';

import { refOf, type OpenedDocument, type Revision } from '@/api/articles';
import { SplitLayout } from '@/app/layouts';
import { buildPath, navigate, usePageTitle, useRoute } from '@/app/router';
import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { useArticleHeader } from '../articles/useArticleHeader';
import { UnsavedChangesNotice } from '../shared/UnsavedChangesNotice';

import { RevisionList } from './RevisionList';
import { selectedRevision } from './revisionList';
import { RevisionPane } from './RevisionPane';

import './versions.css';

interface OpenedVersionsProps {
  opened: OpenedDocument;
  /** Newest first. */
  revisions: readonly Revision[];
  onReload: () => void;
}

/** The versions of an article that has been opened: the list, and the one that is chosen. */
export function OpenedVersions({ opened, revisions: listed, onReload }: OpenedVersionsProps) {
  const { article } = opened;
  const ref = useMemo(() => refOf(article), [article.project_id, article.id]);
  const [revisions, setRevisions] = useState(listed);
  const { pathname, search } = useRoute();
  const selected = selectedRevision(revisions, search);
  const head = revisions.find((revision) => revision.is_head) ?? revisions[0];
  usePageTitle(`${article.title} — versions`);

  const header = useArticleHeader(
    ref,
    'versions',
    <>
      {article.title}
      <span className="versions-where">Version history</span>
    </>,
  );

  const select = (revision: Revision) => navigate(`${pathname}?rev=${revision.ordinal}`, { replace: true });
  const named = (renamed: Revision) =>
    setRevisions((current) => current.map((revision) => (revision.ordinal === renamed.ordinal ? renamed : revision)));

  return (
    <SplitLayout
      project={header}
      actions={
        head ? (
          <>
            <span className="muted">Current: revision {head.ordinal}</span>
            <Button href={buildPath('/projects/:projectId/articles/:articleId/editor', { ...ref })} variant="outline">
              Back to editor
            </Button>
          </>
        ) : undefined
      }
      list={
        <>
          <div className="revision-list-head">
            <h1>Versions</h1>
            <span className="muted">
              Saved versions are kept. While you type, autosaves are merged into one version about every ten minutes.
              Nothing here needs a model.
            </span>
          </div>
          {selected ? <RevisionList revisions={revisions} selected={selected.ordinal} onSelect={select} /> : null}
        </>
      }
    >
      <UnsavedChangesNotice article={ref} />
      {selected && head ? (
        <RevisionPane
          key={selected.ordinal}
          article={ref}
          revision={selected}
          head={head}
          document={opened.document}
          etag={opened.etag}
          onNamed={named}
          onReload={onReload}
        />
      ) : (
        <EmptyState title="No versions yet" description="The first save will be the first version." />
      )}
    </SplitLayout>
  );
}
