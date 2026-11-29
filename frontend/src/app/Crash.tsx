import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { PageTitle } from './router';

import './guards.css';

/** Shown in place of the application when rendering it failed, so a fault is never a blank page. */
export function Crash({ onRetry }: { onRetry: () => void }) {
  return (
    <main id="main" className="guard-state">
      <PageTitle title="Something went wrong" />
      <div role="alert">
        <EmptyState
          title="This page could not be shown"
          headingLevel={1}
          description="Something went wrong while showing it. What you saved is not affected."
          action={
            <div className="guard-state__actions">
              <Button variant="outline" onClick={onRetry}>
                Try again
              </Button>
              <Button variant="secondary" onClick={() => window.location.reload()}>
                Reload the page
              </Button>
            </div>
          }
        />
      </div>
    </main>
  );
}
