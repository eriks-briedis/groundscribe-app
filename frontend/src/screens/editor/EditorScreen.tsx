import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';

import { PendingPage } from '../shared/PendingPage';

import { OpenedEditor } from './OpenedEditor';
import { openForEditing } from './openForEditing';

import './editor-screen.css';

export function EditorScreen({ projectId }: { projectId: string }) {
  const opened = useResource(() => openForEditing(projectId), [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedEditor opened={opened.data.opened} recovery={opened.data.recovery} />;

  return (
    <PendingPage
      opening="Opening the article"
      failure="This article could not be opened."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}
