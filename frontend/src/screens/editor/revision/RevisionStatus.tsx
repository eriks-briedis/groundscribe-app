import type { ArticleRef } from '@/api/articles';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';
import type { LeavingSaving } from '../LeavingLink';
import { ModelCallsLink } from '../ModelCallsLink';
import { StreamPreview } from '../StreamPreview';

import type { ArticleRevision } from './useArticleRevision';

/** How the newest run ended, when it ended badly and nothing has been done about it since: the server's sentence, which is fit to show. */
function lastProblem({ run }: ArticleRevision, newestNote: string | null): string | null {
  const { last } = run;
  if (last === null || last.error === null || run.waiting !== null) return null;
  // Notes changed since are not the notes it failed on.
  return newestNote !== null && Date.parse(newestNote) > Date.parse(last.finished_at) ? null : last.error;
}

interface RevisionStatusProps {
  revision: ArticleRevision;
  /** When the newest note was last changed, as the server wrote it. */
  newestNote: string | null;
  article: ArticleRef;
  saving: LeavingSaving;
}

/** Where the revision stands, other than ready: being written, with a way to stop it, or why it did not come. */
export function RevisionStatus({ revision, newestNote, article, saving }: RevisionStatusProps) {
  const { run } = revision;
  const wait = useCountdown(run.waitUntil);
  const stopped = run.running ? null : lastProblem(revision, newestNote);
  const problem = run.error ?? stopped;

  return (
    <div className="revision-status">
      {run.running ? (
        <>
          <div className="revision-status__running">
            <span className="revision-status__progress">
              <Spinner label="Revising the article…" showLabel />
              {/* Outside the spinner's live region, which would say it again with every piece of text. */}
              <span className="muted">{`about ${run.words} words so far`}</span>
            </span>
            <Button size="sm" variant="secondary" aria-disabled={run.stopping || undefined} onClick={() => void run.stop()}>
              Stop
            </Button>
          </div>
          <details className="revision-status__preview">
            <summary>Show the text as it arrives</summary>
            <StreamPreview text={run.text} label="The revision so far" />
          </details>
          <p className="muted revision-status__line">You can keep writing. Nothing in your article changes until you use the revision.</p>
          {run.jobId === null ? null : <ModelCallsLink article={article} jobId={run.jobId} saving={saving} />}
        </>
      ) : null}
      {problem !== null && !run.running ? (
        <>
          <p className="failure revision-status__line" role="alert">
            {problem}
          </p>
          {stopped !== null && run.last !== null ? (
            <p className="revision-status__line">
              <ModelCallsLink article={article} jobId={run.last.job_id} saving={saving} />
            </p>
          ) : null}
          {stopped !== null && revision.blocked === null ? (
            <Button size="sm" variant="primary" onClick={() => void revision.revise()}>
              Try again
            </Button>
          ) : null}
        </>
      ) : null}
      {run.notice !== null ? (
        <p className="muted revision-status__line" role="status">
          {run.notice}
        </p>
      ) : null}
      {wait > 0 ? (
        <p className="muted revision-status__line" role="timer">
          {`Try again in ${wait}s`}
        </p>
      ) : null}
    </div>
  );
}
