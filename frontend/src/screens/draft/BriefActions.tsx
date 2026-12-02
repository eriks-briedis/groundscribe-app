import type { ArticleRef } from '@/api/articles';
import { buildPath, Link } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { useCountdown } from '../auth/useCountdown';

interface BriefActionsProps {
  article: ArticleRef;
  /** A request is out. */
  sending: boolean;
  /** A draft is already being written, so another cannot be asked for. */
  running: boolean;
  noConnection: boolean;
  wait: { until: number; detail: string } | null;
}

/** The buttons of the brief, and what is said about sending it. */
export function BriefActions({ article, sending, running, noConnection, wait }: BriefActionsProps) {
  const waiting = useCountdown(wait?.until ?? null);

  return (
    <>
      {noConnection ? (
        <Banner tone="warning">
          Drafting needs a model connection. <Link to="/settings/model">Add one in Settings</Link>
        </Banner>
      ) : null}
      {waiting > 0 && wait !== null ? (
        <p className="muted" role="status">
          {wait.detail}
        </p>
      ) : null}
      <div className="draft-actions">
        <Button type="submit" variant="primary" size="xl" aria-disabled={sending || waiting > 0 || undefined} disabled={running}>
          {waiting > 0 ? `Try again in ${waiting}s` : 'Generate draft'}
        </Button>
        <Button href={buildPath('/projects/:projectId/articles/:articleId/editor', { ...article })} variant="secondary" size="xl">
          Back to the editor
        </Button>
        <span className="draft-actions__note muted">Sends this brief and the selected sources to your model connection.</span>
      </div>
    </>
  );
}
