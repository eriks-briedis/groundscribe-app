import { Link } from '@/app/router';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';

import type { ProjectClaimsState } from './useProjectClaims';

const PACE = 'Checks run after you pause and never block typing.';

function Progress({ claims }: { claims: ProjectClaimsState }) {
  const { progress } = claims.check;
  return (
    <p className="check-status__running check-status__line">
      <Spinner label="Checking…" size={14} showLabel />
      {progress ? <span className="muted">{`${progress.done} of ${progress.total}`}</span> : null}
    </p>
  );
}

function Lines({ claims }: { claims: ProjectClaimsState }) {
  const { check } = claims;
  if (check.running) return <Progress claims={claims} />;
  if (check.error !== null) return <p className="failure check-status__line">{check.error}</p>;

  const noConnection = claims.connection === 'none';
  const noSource = !claims.hasReadySource;
  if (!noConnection && !noSource) {
    return (
      <p className="muted check-status__line">
        {check.last === null ? 'Not checked yet.' : `Checked at revision ${check.last.revision_ordinal}.`} {PACE}
      </p>
    );
  }
  return (
    <>
      {noConnection ? (
        <p className="muted check-status__line">
          Checking needs a model connection. <Link to="/settings/model">Add one in Settings</Link>
        </p>
      ) : null}
      {noSource ? <p className="muted check-status__line">Add sources to check claims against.</p> : null}
    </>
  );
}

/** Where checking stands, and the button to start one. */
export function CheckStatus({ claims }: { claims: ProjectClaimsState }) {
  const waiting = useCountdown(claims.check.waitUntil);
  return (
    <section className="check-status" aria-label="Checking">
      <Lines claims={claims} />
      <Button size="md" disabled={claims.check.running || !claims.canCheck || waiting > 0} onClick={() => void claims.checkNow()}>
        Check now
      </Button>
      {waiting > 0 ? <p className="muted check-status__line" role="status">{`Try again in ${waiting}s`}</p> : null}
    </section>
  );
}
