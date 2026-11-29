import { useEffect, useRef, useState } from 'react';

import type { CheckProgress } from './useCheckJob';
import type { ProjectClaimsState } from './useProjectClaims';
import { outcomeMessage, waitingMessage } from './recheckBarText';

/** How long the outcome of a check stays on screen. */
export const OUTCOME_SHOWN_MS = 6000;

export type RecheckBarView =
  | { phase: 'waiting'; text: string; dismiss: () => void }
  | { phase: 'checking'; progress: CheckProgress | null }
  | { phase: 'done'; text: string };

interface RecheckBar {
  /** What the bar shows, or `null` while there is nothing to say. */
  view: RecheckBarView | null;
  /** What a screen reader is told: it changes when the bar's phase does, and not as the counts move. */
  announcement: string;
}

/**
 * What the recheck bar says: that claims are waiting for a check, how the check is going, and how it ended.
 *
 * A bar that was dismissed stays away while the same claims are waiting, and comes back when the set
 * changes. The end of a check is told once the list has caught up with it, so that the counts are the new ones.
 */
export function useRecheckBar(claims: ProjectClaimsState): RecheckBar {
  const { waiting, notice, check, counts } = claims;
  const key = waiting.ids.join(',');
  const [dismissedKey, setDismissedKey] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<string | null>(null);
  // Set when a check was seen running: the moment its last result was, so that the end can be told from the list catching up.
  const ran = useRef<{ finishedAt: string | null } | null>(null);
  const finishedAt = check.last?.finished_at ?? null;

  useEffect(() => {
    if (key === '') setDismissedKey(null);
  }, [key]);

  useEffect(() => {
    if (check.running && ran.current === null) ran.current = { finishedAt };
  }, [check.running, finishedAt]);

  useEffect(() => {
    if (check.running || ran.current === null) return;
    if (check.error !== null) {
      ran.current = null;
      return;
    }
    if (finishedAt === ran.current.finishedAt) return;
    ran.current = null;
    setOutcome(outcomeMessage(counts));
  }, [check.running, check.error, finishedAt, counts]);

  useEffect(() => {
    if (outcome === null) return undefined;
    const timer = setTimeout(() => setOutcome(null), OUTCOME_SHOWN_MS);
    return () => clearTimeout(timer);
  }, [outcome]);

  let view: RecheckBarView | null = null;
  if (check.running) view = { phase: 'checking', progress: check.progress };
  else if (outcome !== null) view = { phase: 'done', text: outcome };
  else if (key !== '' && key !== dismissedKey) {
    view = { phase: 'waiting', text: waitingMessage(waiting, notice), dismiss: () => setDismissedKey(key) };
  }

  const phase = view?.phase ?? null;
  const text = view === null ? '' : view.phase === 'checking' ? 'Checking…' : view.text;
  const latestText = useRef(text);
  useEffect(() => {
    latestText.current = text;
  });
  const [announcement, setAnnouncement] = useState('');
  useEffect(() => setAnnouncement(latestText.current), [phase]);

  return { view, announcement };
}
