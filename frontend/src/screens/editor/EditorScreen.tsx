import { openDocument } from '@/api/projects';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';

import { OpenedEditor } from './OpenedEditor';

import './editor-screen.css';

export function EditorScreen({ projectId }: { projectId: string }) {
  const opened = useResource(() => openDocument(projectId), [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedEditor opened={opened.data} />;

  return (
    <PendingPage
      opening="Opening the article"
      failure="This article could not be opened."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
