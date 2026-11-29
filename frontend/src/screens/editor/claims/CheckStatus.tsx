import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';
import { LeavingTextLink } from '../LeavingLink';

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

/** Where the last check left things when it had no source to compare with. */
function withoutSources({ last }: ProjectClaimsState['check']): string {
  if (last === null || last.proposed === 0) return 'No sources yet. Add a source to check claims.';
  return last.revision_ordinal === null
    ? 'Claims marked. Add a source to check them.'
    : `Claims marked at revision ${last.revision_ordinal}. Add a source to check them.`;
}

function whereItStands({ last }: ProjectClaimsState['check']): string {
  if (last === null) return 'Not checked yet.';
  return last.revision_ordinal === null ? 'Checked.' : `Checked at revision ${last.revision_ordinal}.`;
}

function Lines({ claims }: { claims: ProjectClaimsState }) {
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
        <p className="muted check-status__line">
          Checking needs a model connection.{' '}
          <LeavingTextLink to="/settings/model" saving={claims.saving}>
            Add one in Settings
          </LeavingTextLink>
        </p>
      ) : null}
      {claims.hasReadySource ? null : <p className="muted check-status__line">{withoutSources(check)}</p>}
    </>
  );
}

/** Where checking stands, and the button to start one. Marking the article's claims needs no source. */
export function CheckStatus({ claims }: { claims: ProjectClaimsState }) {
  const waiting = useCountdown(claims.check.waitUntil);
  return (
    <section className="check-status" aria-label="Checking">
      <Lines claims={claims} />
      <Button size="md" disabled={claims.check.running || claims.connection !== 'present' || waiting > 0} onClick={() => void claims.checkNow()}>
        Check now
      </Button>
      {waiting > 0 ? <p className="muted check-status__line" role="status">{`Try again in ${waiting}s`}</p> : null}
    </section>
  );
}
