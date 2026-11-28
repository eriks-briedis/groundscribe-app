import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import './guards.css';

/** Shown in place of the application when rendering it failed, so a fault is never a blank page. */
export function Crash({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="guard-state" role="alert">
      <EmptyState
        title="This page could not be shown"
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
  );
}
