import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { PageLayout } from './layouts';
import { PageTitle, useRoute } from './router';

/** Shown for an address nothing lives at, and for one this person may not open. */
export function NotFoundScreen() {
  // A project that is gone is the one place the person may have been taken to by a remembered address.
  const { params } = useRoute();
  const inProject = params.projectId !== undefined;
  return (
    <PageLayout>
      <PageTitle title="Page not found" />
      <EmptyState
        title="Page not found"
        headingLevel={1}
        description="Nothing lives at this address."
        action={
          <Button href="/projects" variant="outline">
            {inProject ? 'Go to your projects' : 'Go to Projects'}
          </Button>
        }
      />
    </PageLayout>
  );
}
