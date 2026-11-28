import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { PageLayout } from './layouts';
import { PageTitle } from './router';

/** Shown for an address nothing lives at, and for one this person may not open. */
export function NotFoundScreen() {
  return (
    <PageLayout>
      <PageTitle title="Page not found" />
      <EmptyState
        title="Page not found"
        description="Nothing lives at this address."
        action={
          <Button href="/projects" variant="outline">
            Go to Projects
          </Button>
        }
      />
    </PageLayout>
  );
}
