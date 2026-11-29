import type { LastEditRun } from '@/api/comments';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';

import type { Fixing } from './useFixing';

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** How a run that has ended went, in whole sentences. */
function summaryOf(run: LastEditRun): string {
  const parts: string[] = [];
  if (run.status === 'cancelled') parts.push('Stopped.');
  parts.push(run.proposed === 0 ? 'No edits were proposed.' : `${plural(run.proposed, 'edit was', 'edits were')} proposed.`);
  if (run.failed > 0) parts.push(`${plural(run.failed, 'comment', 'comments')} could not be answered. Each card says why.`);
  if (run.skipped > 0) parts.push(`${plural(run.skipped, 'comment was', 'comments were')} left out because the commented text is no longer in the article.`);
  return parts.join(' ');
}

interface RunStatusProps {
  fixing: Fixing;
  lastRun: LastEditRun | null;
}

/** Where writing the edits stands: running with a way to stop it, or how the last run went. Each line is announced as it appears. */
export function RunStatus({ fixing, lastRun }: RunStatusProps) {
  const waiting = useCountdown(fixing.waitUntil);
  const { running, progress } = fixing;
  const label = progress ? `Writing edits… ${progress.done} of ${progress.total}` : 'Writing edits…';
  const ended = !running && fixing.finished && lastRun !== null;
  const problem = fixing.error ?? (ended ? lastRun.error : null);

  return (
    <div className="comments-run">
      {running ? (
        <div className="comments-run__running">
          <Spinner label={label} showLabel />
          <Button size="sm" variant="secondary" aria-disabled={fixing.stopping || undefined} onClick={() => void fixing.stop()}>
            Stop
          </Button>
        </div>
      ) : null}
      {ended ? (
        <p className="muted comments-run__line" role="status">
          {summaryOf(lastRun)}
        </p>
      ) : null}
      {problem !== null && !running ? (
        <p className="failure comments-run__line" role="alert">
          {problem}
        </p>
      ) : null}
      {fixing.notice !== null ? (
        <p className="muted comments-run__line" role="status">
          {fixing.notice}
        </p>
      ) : null}
      {waiting > 0 ? (
        <p className="muted comments-run__line" role="status">
          {`Try again in ${waiting}s`}
        </p>
      ) : null}
    </div>
  );
}
