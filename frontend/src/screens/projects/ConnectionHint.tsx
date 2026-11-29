import { useState } from 'react';

import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { useModelConnection } from '../settings/model/useModelConnection';

import { connectionHintDismissed, dismissConnectionHint } from './connectionHint';

/**
 * Once, for a person with no model connection: what needs one and what does not.
 *
 * It never blocks anything. "Not now" is remembered for this person; a
 * connection ends it for good.
 */
export function ConnectionHint() {
  const { user } = useSession();
  const { connection } = useModelConnection();
  const userId = user?.id ?? null;
  const [dismissed, setDismissed] = useState(() => userId !== null && connectionHintDismissed(userId));

  if (userId === null || connection !== 'none' || dismissed) return null;

  return (
    <Banner
      actions={
        <>
          <Button href="/settings/model" variant="outline">
            Add a model connection
          </Button>
          <Button
            onClick={() => {
              dismissConnectionHint(userId);
              setDismissed(true);
            }}
          >
            Not now
          </Button>
        </>
      }
    >
      Drafting, requested edits and claim checking need a model connection. Writing, sources and export work without one.
    </Banner>
  );
}
