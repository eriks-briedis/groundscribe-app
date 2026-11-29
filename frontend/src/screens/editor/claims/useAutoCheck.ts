import { useEffect, useRef } from 'react';

import type { SaveStatus } from '../documentSaver';

import { autoCheckDelay, shouldAutoCheck, type AutoCheckInputs } from './shouldAutoCheck';
import { usePageVisible } from './usePageVisible';

type Conditions = Omit<AutoCheckInputs, 'now' | 'savedSince' | 'lastAutoAt' | 'visible' | 'followedCheck'>;

/**
 * Starts a check by itself once the writer has paused with the text saved.
 *
 * The timer is set for the moment the time conditions can first hold and
 * looks at everything else when it fires, so a change in any condition simply
 * sets it again. A check is asked for once after each finished check, so one
 * that left results out is followed by one more, and no more until another ends.
 */
export function useAutoCheck(status: SaveStatus, revision: number, conditions: Conditions, start: () => void): void {
  const visible = usePageVisible();
  const savedSince = useRef<number | null>(status === 'saved' ? Date.now() : null);
  const lastAutoAt = useRef<number | null>(null);
  const followedCheck = useRef<string | null>(null);
  const latest = useRef({ conditions, visible, start });

  useEffect(() => {
    savedSince.current = status === 'saved' ? Date.now() : null;
  }, [status, revision]);

  useEffect(() => {
    latest.current = { conditions, visible, start };
  });

  const { checkRunning, hasReadySource, connection, stopped, claims, lastCheckFinishedAt, lastCheckDiscarded } = conditions;
  useEffect(() => {
    const delay = autoCheckDelay({ now: Date.now(), savedSince: savedSince.current, lastAutoAt: lastAutoAt.current });
    if (delay === null) return undefined;
    const timer = setTimeout(() => {
      const current = latest.current;
      const inputs = {
        ...current.conditions,
        visible: current.visible,
        now: Date.now(),
        savedSince: savedSince.current,
        lastAutoAt: lastAutoAt.current,
        followedCheck: followedCheck.current,
      };
      if (!shouldAutoCheck(inputs)) return;
      lastAutoAt.current = inputs.now;
      followedCheck.current = inputs.lastCheckFinishedAt;
      current.start();
    }, delay);
    return () => clearTimeout(timer);
  }, [status, revision, visible, checkRunning, hasReadySource, connection, stopped, claims, lastCheckFinishedAt, lastCheckDiscarded]);
}
