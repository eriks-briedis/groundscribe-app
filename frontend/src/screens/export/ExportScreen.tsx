import { openDocument } from '@/api/projects';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';

import { OpenedExport } from './OpenedExport';

export function ExportScreen({ projectId }: { projectId: string }) {
  const opened = useResource(() => openDocument(projectId), [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedExport opened={opened.data} />;

  return (
    <PendingPage
      opening="Opening the article"
      failure="This article could not be opened for export."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
