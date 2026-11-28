import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { PageLayout } from './layouts';

/** Shown for an address nothing lives at, and for one this person may not open. */
export function NotFoundScreen() {
  return (
    <PageLayout>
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
