import type { ArticleRef } from '@/api/articles';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';
import { ModelCallsLink } from '../ModelCallsLink';

import { MissingConnection } from './MissingConnection';
import type { ArticleClaimsState } from './useArticleClaims';

const PACE = 'Checks run after you pause and never block typing.';

function Progress({ claims }: { claims: ArticleClaimsState }) {
  const { progress } = claims.check;
  return (
    <p className="check-status__running check-status__line">
      <Spinner label="Checking…" size={14} showLabel live={false} />
      {/* Seen, not announced: the region around says "Checking…" once, and then how the check ended. */}
      {progress ? <span className="muted" aria-hidden="true">{`${progress.done} of ${progress.total}`}</span> : null}
    </p>
  );
}

/** Where the last check left things when it had no source to compare with. */
function withoutSources({ last }: ArticleClaimsState['check']): string {
  if (last === null || last.proposed === 0) return 'No sources yet. Add a source to check claims.';
  return last.revision_ordinal === null
    ? 'Claims marked. Add a source to check them.'
    : `Claims marked at revision ${last.revision_ordinal}. Add a source to check them.`;
}

function whereItStands({ last }: ArticleClaimsState['check']): string {
  if (last === null) return 'Not checked yet.';
  return last.revision_ordinal === null ? 'Checked.' : `Checked at revision ${last.revision_ordinal}.`;
}

function Lines({ claims }: { claims: ArticleClaimsState }) {
  const { check } = claims;
  if (check.running) return <Progress claims={claims} />;
  if (check.error !== null) return <p className="failure check-status__line">{check.error}</p>;

  const noConnection = claims.connection === 'none';
  if (!noConnection && claims.hasReadySource) {
    return <p className="muted check-status__line">{`${whereItStands(check)} ${PACE}`}</p>;
  }
  return (
    <>
      {noConnection ? (
        <MissingConnection what="Checking" saving={claims.saving} className="check-status__line" />
      ) : null}
      {claims.hasReadySource ? null : <p className="muted check-status__line">{withoutSources(check)}</p>}
    </>
  );
}

/** Where checking stands, and the button to start one: the main action of the rail while claims wait for a check. Marking the article's claims needs no source. */
export function CheckStatus({ claims, article }: { claims: ArticleClaimsState; article: ArticleRef }) {
  const waiting = useCountdown(claims.check.waitUntil);
  return (
    <section className="check-status" aria-label="Checking">
      {/* One region for the whole life of a check, so that what it ends in is announced as well as that it began. */}
      <div className="check-status__lines" role="status">
        <Lines claims={claims} />
      </div>
      {/* Waiting rather than disabled while a check runs, so the button that started it keeps the focus. */}
      <Button
        size="md"
        variant={claims.waiting.ids.length > 0 ? 'primary' : 'secondary'}
        disabled={claims.connection !== 'present'}
        aria-disabled={claims.check.running || waiting > 0 || undefined}
        onClick={() => void claims.checkNow()}
      >
        Check now
      </Button>
      {claims.checkJobId === null ? null : <ModelCallsLink article={article} jobId={claims.checkJobId} saving={claims.saving} />}
      {/* A timer, which a screen reader does not read out every second. */}
      {waiting > 0 ? <p className="muted check-status__line" role="timer">{`Try again in ${waiting}s`}</p> : null}
    </section>
  );
}
