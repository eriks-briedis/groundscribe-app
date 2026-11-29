import type { LastEditRun } from '@/api/comments';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';

import { summaryOf } from './runSummary';
import type { Fixing } from './useFixing';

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
  // Only the list's sentence for a run that stopped: the stream's is whatever the job stored when it died.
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
