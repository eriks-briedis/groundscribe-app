import { openDocument } from '@/api/projects';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';

import { OpenedSources } from './OpenedSources';

export function SourcesScreen({ projectId }: { projectId: string }) {
  // Opening the article is how the project's title is learned, and how an unknown project is told from a known one.
  const opened = useResource(() => openDocument(projectId), [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedSources project={opened.data.project} />;

  return (
    <PendingPage
      opening="Opening the sources"
      failure="The sources could not be opened."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
