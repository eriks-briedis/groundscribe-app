import { getDraft } from '@/api/draft';
import { openDocument } from '@/api/projects';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';

import { OpenedDraft } from './OpenedDraft';

/** The brief for a project's draft; what the server knows of the project and of its drafts comes first. */
export function DraftScreen({ projectId }: { projectId: string }) {
  // Opening the article is how the project's title is learned, and how an unknown project is told from a known one.
  const opened = useResource(async () => {
    const [article, state] = await Promise.all([openDocument(projectId), getDraft(projectId)]);
    return { project: article.project, state };
  }, [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedDraft project={opened.data.project} state={opened.data.state} />;

  return (
    <PendingPage
      opening="Opening the draft brief"
      failure="The draft brief could not be opened."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
