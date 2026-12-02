import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react';

import type { ArticleRef } from '@/api/articles';
import { checkClaims, type CheckScope, type CheckSummary, type Claim, type ClaimCounts, type ClaimStatus } from '@/api/claims';
import { ApiError } from '@/api/client';
import type { Source } from '@/api/sources';
import type { EditorClaimState, EditorHandle } from '@/editor';

import { useModelConnection, type ConnectionState } from '../../settings/model/useModelConnection';
import type { LeavingSaving } from '../LeavingLink';
import type { DocumentSaving } from '../useDocumentSaving';

import { claimsInDocumentOrder, nextClaimInStatus } from './documentOrder';
import { EDITOR_STATE } from './stateNames';
import { useAutoCheck } from './useAutoCheck';
import { useCheckJob, type CheckProgress, type DiscardNotice } from './useCheckJob';
import { useClaimActions, type ClaimActions } from './useClaimActions';
import { useClaimList } from './useClaimList';
import { usePlacedProposals } from './usePlacedProposals';
import { waitingForCheck, type WaitingClaims } from './waitingForCheck';

const NO_COUNTS: ClaimCounts = { unchecked: 0, evidence_linked: 0, needs_rechecking: 0, unsupported: 0, contradicted: 0, resolved: 0 };
const NO_CLAIMS: readonly Claim[] = [];

interface CheckView {
  running: boolean;
  progress: CheckProgress | null;
  last: CheckSummary | null;
  /** The sentence for a check that stopped or could not start. */
  error: string | null;
  /** When checks were asked to slow down until, in milliseconds since the epoch. */
  waitUntil: number | null;
}

export interface ArticleClaimsState extends ClaimActions {
  loaded: boolean;
  /** The first read of the list did not work; `reload` tries again. */
  loadFailed: boolean;
  reload: () => void;
  /** The article's saving, for links that leave the editor and wait for it. */
  saving: LeavingSaving;
  claims: readonly Claim[];
  counts: ClaimCounts;
  byId: ReadonlyMap<string, Claim>;
  /** The editor's name for each claim's state. */
  claimStates: Readonly<Record<string, EditorClaimState>>;
  check: CheckView;
  /** The check that is running, or the one that ran last since this page was opened; `null` before the first. */
  checkJobId: string | null;
  connection: ConnectionState;
  /** Something found out there is no model connection after all. */
  markConnectionMissing: () => void;
  /** The sources the writer has since marked as an existing draft: their links no longer count as evidence. */
  draftSources: ReadonlySet<string>;
  hasReadySource: boolean;
  /** A model connection and a source that was read: what a check of claims compares. */
  canCheck: boolean;
  /** Results the last check left out, because the article or its sources changed while it ran. */
  notice: DiscardNotice | null;
  /** The claims a check is due for: what the bar and the rail's button call attention to. */
  waiting: WaitingClaims;
  selectedId: string | null;
  selected: Claim | null;
  select: (claimId: string | null) => void;
  /** Selects the next claim in this state after the selected one, in reading order, and scrolls to it. */
  jumpTo: (status: ClaimStatus) => void;
  checkNow: () => Promise<void>;
  recheck: (claimId: string) => Promise<void>;
  /** "Not a factual claim": takes the mark out of the article, and the next save lets the claim go. */
  unmark: (claimId: string) => void;
}

interface Inputs {
  editor: RefObject<EditorHandle | null>;
  saving: DocumentSaving;
  sources: readonly Source[];
}

type Origin = 'manual' | 'automatic';

/** The claims of an article: read from the server, kept current, checked on request, and shown in the editor. */
export function useArticleClaims(article: ArticleRef, { editor, saving, sources }: Inputs): ArticleClaimsState {
  const { list, failed: loadFailed, refresh, refreshSoon } = useClaimList(article);
  const { connection, markMissing } = useModelConnection();
  const [selectedId, select] = useState<string | null>(null);
  const [waitUntil, setWaitUntil] = useState<number | null>(null);
  const [stopped, setStopped] = useState(false);
  const origin = useRef<Origin>('manual');
  const starting = useRef(false);
  const followed = useRef(new Set<string>());

  const job = useCheckJob({
    onProgress: refreshSoon,
    onEnd: (failed) => {
      if (failed && origin.current === 'automatic') setStopped(true);
      if (!failed && origin.current === 'manual') setStopped(false);
      void refresh();
    },
  });
  const { follow, fail } = job;

  const claims = list?.claims ?? NO_CLAIMS;
  const byId = useMemo(() => new Map(claims.map((claim) => [claim.id, claim])), [claims]);
  const claimStates = useMemo(() => Object.fromEntries(claims.map((claim) => [claim.id, EDITOR_STATE[claim.state]])), [claims]);
  const last = list?.check.last ?? null;
  // A draft the writer brought is never evidence, so it gives a check nothing to compare with.
  const draftSources = useMemo(() => new Set(sources.filter((source) => source.role === 'draft').map((source) => source.id)), [sources]);
  const hasReadySource = sources.some((source) => source.role === 'source' && source.revision.status === 'ready');
  const waiting = useMemo(() => waitingForCheck(claims, hasReadySource, last?.finished_at ?? null), [claims, hasReadySource, last?.finished_at]);

  // A check started elsewhere, or before this page was opened, is followed to its end like one started here.
  const runningJobId = list?.check.running_job_id ?? null;
  useEffect(() => {
    if (runningJobId === null || followed.current.has(runningJobId)) return;
    followed.current.add(runningJobId);
    follow(runningJobId);
  }, [runningJobId, follow]);

  // Saving changes what the server knows of every claim: sentences edited, marks added or taken out.
  const previousStatus = useRef(saving.status);
  useEffect(() => {
    if (saving.status === 'saved' && previousStatus.current !== 'saved') refreshSoon();
    previousStatus.current = saving.status;
  }, [saving.status, refreshSoon]);

  // A source that was read again may have moved the passages its links point at.
  const readSources = sources.filter((source) => source.revision.status === 'ready').map((source) => `${source.id}:${source.revision.ordinal}`).join();
  const knownSources = useRef(readSources);
  useEffect(() => {
    if (knownSources.current !== readSources) refreshSoon();
    knownSources.current = readSources;
  }, [readSources, refreshSoon]);

  usePlacedProposals(article, editor, list?.pending ?? NO_CLAIMS, refresh, saving.status);
  const actions = useClaimActions(article, refresh);

  const startCheck = useCallback(
    async (scope: CheckScope, claimIds: readonly string[] | undefined, by: Origin) => {
      if (starting.current || job.running) return;
      starting.current = true;
      try {
        // The check reads the saved article, so what was typed a moment ago is sent first.
        await saving.saveBeforeLeaving();
        const outcome = await checkClaims(article, scope, claimIds);
        if (outcome.status === 'started') {
          origin.current = by;
          setWaitUntil(null);
          followed.current.add(outcome.jobId);
          follow(outcome.jobId);
        } else if (outcome.status === 'no_connection') {
          markMissing();
        } else {
          setWaitUntil(Date.now() + outcome.retryAfter * 1000);
        }
      } catch (failure) {
        fail(failure instanceof ApiError ? failure.detail : 'The check could not be started.');
        if (by === 'automatic') setStopped(true);
      } finally {
        starting.current = false;
      }
    },
    [article, saving, job.running, follow, fail, markMissing],
  );

  useAutoCheck(
    saving.status,
    saving.revision,
    {
      checkRunning: job.running,
      hasReadySource,
      connection,
      stopped: stopped || (last !== null && last.error !== null),
      claims,
      lastCheckFinishedAt: last?.finished_at ?? null,
      lastCheckDiscarded: last?.discarded ?? 0,
    },
    () => void startCheck('open', undefined, 'automatic'),
  );

  const jumpTo = (status: ClaimStatus) => {
    const handle = editor.current;
    if (!handle) return;
    const next = nextClaimInStatus(claimsInDocumentOrder(handle.getDocument()), byId, status, selectedId);
    if (next === null) return;
    select(next);
    handle.scrollToAnnotation('claim', next);
  };

  const unmark = (claimId: string) => {
    editor.current?.removeAnnotation('claim', claimId);
    select(null);
    // The panel with the button that was pressed is gone: the keyboard goes on in the article.
    editor.current?.focus();
  };

  return {
    loaded: list !== null,
    loadFailed: list === null && loadFailed,
    reload: () => void refresh(),
    saving,
    claims,
    counts: list?.counts ?? NO_COUNTS,
    byId,
    claimStates,
    check: { running: job.running, progress: job.progress, last, error: job.error ?? last?.error ?? null, waitUntil },
    checkJobId: job.jobId,
    connection,
    markConnectionMissing: markMissing,
    draftSources,
    hasReadySource,
    canCheck: hasReadySource && connection === 'present',
    notice: job.notice,
    waiting,
    selectedId,
    selected: selectedId === null ? null : (byId.get(selectedId) ?? null),
    select,
    jumpTo,
    checkNow: () => startCheck('all', undefined, 'manual'),
    recheck: (claimId) => startCheck('claims', [claimId], 'manual'),
    ...actions,
    unmark,
  };
}
