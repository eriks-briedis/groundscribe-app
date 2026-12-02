import type { ArticleRef } from '@/api/articles';
import type { LastEditRun } from '@/api/comments';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';
import type { LeavingSaving } from '../LeavingLink';
import { ModelCallsLink } from '../ModelCallsLink';

import { summaryOf } from './runSummary';
import type { Fixing } from './useFixing';

interface RunStatusProps {
  fixing: Fixing;
  lastRun: LastEditRun | null;
  article: ArticleRef;
  saving: LeavingSaving;
}

/** Where writing the edits stands: running with a way to stop it, or how the last run went. Each line is announced as it appears. */
export function RunStatus({ fixing, lastRun, article, saving }: RunStatusProps) {
  const waiting = useCountdown(fixing.waitUntil);
  const { running, progress } = fixing;
  const ended = !running && fixing.finished && lastRun !== null;
  // Only the list's sentence for a run that stopped: the stream's is whatever the job stored when it died.
  const problem = fixing.error ?? (ended ? lastRun.error : null);

  return (
    <div className="comments-run">
      {running ? (
        <div className="comments-run__running">
          <span className="comments-run__progress">
            <Spinner label="Writing edits…" showLabel />
            {/* Outside the spinner's live region, which would say it again with every group of comments. */}
            {progress ? <span className="muted">{`${progress.done} of ${progress.total}`}</span> : null}
          </span>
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
      {ended ? (
        <p className="comments-run__line">
          <ModelCallsLink article={article} jobId={lastRun.job_id} saving={saving} />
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
        <p className="muted comments-run__line" role="timer">
          {`Try again in ${waiting}s`}
        </p>
      ) : null}
    </div>
  );
}
