import { useLayoutEffect, useRef, type RefObject } from 'react';

import { Button } from '@/ui/Button';
import { Icon } from '@/ui/Icon';
import { IconButton } from '@/ui/IconButton';
import { Spinner } from '@/ui/Spinner';

import { useCountdown } from '../../auth/useCountdown';

import { MissingConnection } from './MissingConnection';
import type { RecheckBarView } from './useRecheckBar';
import { useRecheckBar } from './useRecheckBar';
import type { ProjectClaimsState } from './useProjectClaims';

/**
 * Focus left on a bar that goes away would fall to the top of the page. The main region takes it, as it does
 * for a banner that is dismissed; this runs before the bar leaves the page, while the focus can still be seen.
 */
function useFocusWhenGone(bar: RefObject<HTMLDivElement | null>) {
  useLayoutEffect(() => {
    const node = bar.current;
    return () => {
      if (!node?.contains(document.activeElement)) return;
      const main = node.closest<HTMLElement>('main');
      if (!main) return;
      if (!main.hasAttribute('tabindex')) main.tabIndex = -1;
      main.focus();
    };
  }, [bar]);
}

function Message({ view }: { view: RecheckBarView }) {
  if (view.phase === 'checking') {
    return (
      <span className="recheck-bar__text">
        <Spinner label="Checking…" size={14} showLabel live={false} />
        {/* Seen, not announced: the live region says "Checking…" once and then how the check ended. */}
        {view.progress ? <span className="muted" aria-hidden="true">{`${view.progress.done} of ${view.progress.total}`}</span> : null}
      </span>
    );
  }
  return <span className="recheck-bar__text">{view.text}</span>;
}

function Bar({ view, claims }: { view: RecheckBarView; claims: ProjectClaimsState }) {
  const bar = useRef<HTMLDivElement>(null);
  useFocusWhenGone(bar);
  const waitingForTurn = useCountdown(claims.check.waitUntil);
  const noConnection = claims.connection === 'none';
  const error = view.phase === 'waiting' ? claims.check.error : null;

  return (
    <div ref={bar} className="recheck-bar" role="group" aria-label="Claims waiting for a check">
      <Icon name={view.phase === 'done' ? 'check' : 'recheck'} size={18} className="recheck-bar__icon" />
      <div className="recheck-bar__body">
        <Message view={view} />
        {error !== null ? <span className="failure recheck-bar__text">{error}</span> : null}
        {view.phase === 'waiting' && noConnection ? <MissingConnection what="Checking" saving={claims.saving} className="recheck-bar__text" /> : null}
        {view.phase === 'waiting' && waitingForTurn > 0 ? <span className="muted recheck-bar__text" role="timer">{`Try again in ${waitingForTurn}s`}</span> : null}
      </div>
      {view.phase === 'done' || (view.phase === 'waiting' && noConnection) ? null : (
        // Waiting rather than disabled while a check runs, so that the button that started it keeps the focus.
        <Button
          variant="primary"
          disabled={claims.connection !== 'present'}
          aria-disabled={view.phase === 'checking' || waitingForTurn > 0 || undefined}
          onClick={() => void claims.checkNow()}
        >
          Check now
        </Button>
      )}
      {view.phase === 'waiting' ? <IconButton icon="close" label="Dismiss" size="md" onClick={view.dismiss} /> : null}
    </div>
  );
}

/**
 * A bar over the bottom of the article, for when claims are waiting for a check, while one runs, and for a
 * moment when it has ended. It never takes the focus. One live region carries what it says, and it speaks when
 * the bar's phase changes and not as the counts move.
 */
export function RecheckBar({ claims }: { claims: ProjectClaimsState }) {
  const { view, announcement } = useRecheckBar(claims);
  return (
    <>
      <div className="visually-hidden" role="status">
        {announcement}
      </div>
      {view ? <Bar view={view} claims={claims} /> : null}
    </>
  );
}
