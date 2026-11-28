import { PageLayout } from '@/app/layouts';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

interface PendingPageProps {
  /** What is going on while it loads, as the spinner says it: "Opening the article". */
  opening: string;
  /** What is said first when it fails. */
  failure: string;
  /** The server's reason; `null` while still loading. */
  error: string | null;
  onRetry: () => void;
}

/** A project screen's page before its data is there: a spinner, or the reason it is not and a way to try again. */
export function PendingPage({ opening, failure, error, onRetry }: PendingPageProps) {
  return (
    <PageLayout>
      {error !== null ? (
        <Banner
          tone="error"
          title={failure}
          actions={
            <Button variant="secondary" onClick={onRetry}>
              Try again
            </Button>
          }
        >
          {error}
        </Banner>
      ) : (
        <Spinner label={opening} showLabel />
      )}
    </PageLayout>
  );
}
