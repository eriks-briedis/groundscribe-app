import { listRevisions, openDocument } from '@/api/projects';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';

import { OpenedVersions } from './OpenedVersions';

/** The article as it is now, and every version it has had. */
async function loadVersions(projectId: string) {
  const [opened, revisions] = await Promise.all([openDocument(projectId), listRevisions(projectId)]);
  return { opened, revisions };
}

export function VersionsScreen({ projectId }: { projectId: string }) {
  const loaded = useResource(() => loadVersions(projectId), [projectId]);

  if (loaded.errorStatus === 404) return <NotFoundScreen />;
  // A reload shows the spinner too, so that everything on the page is drawn afresh from what came back.
  if (loaded.error === null && loaded.data !== null && !loaded.loading) {
    return <OpenedVersions opened={loaded.data.opened} revisions={loaded.data.revisions} onReload={loaded.reload} />;
  }

  return (
    <PendingPage
      opening="Opening the version history"
      failure="The version history could not be opened."
      error={loaded.error}
      onRetry={loaded.reload}
    />
  );
}
