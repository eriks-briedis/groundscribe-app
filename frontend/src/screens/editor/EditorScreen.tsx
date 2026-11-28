import { openDocument } from '@/api/projects';
import { PageLayout } from '@/app/layouts';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { OpenedEditor } from './OpenedEditor';

import './editor-screen.css';

export function EditorScreen({ projectId }: { projectId: string }) {
  const opened = useResource(() => openDocument(projectId), [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) return <OpenedEditor opened={opened.data} />;

  return (
    <PageLayout>
      {opened.error !== null ? (
        <Banner tone="error" title="This article could not be opened.">
          {opened.error}
          <span className="banner-actions">
            <Button variant="secondary" onClick={opened.reload}>
              Try again
            </Button>
          </span>
        </Banner>
      ) : (
        <Spinner label="Loading" showLabel />
      )}
    </PageLayout>
  );
}
