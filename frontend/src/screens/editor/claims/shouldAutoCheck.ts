import type { ClaimStatus } from '@/api/claims';

import type { ConnectionState } from '../../settings/model/useModelConnection';

/** Quiet time, with the text saved, before a check starts by itself. */
export const AUTO_CHECK_QUIET_MS = 20_000;

/** A check starts by itself at most this often: the writer pays for every model call. */
export const AUTO_CHECK_INTERVAL_MS = 120_000;

export interface AutoCheckInputs {
  now: number;
  /** When the text became saved with nothing typed since, or `null` while there is unsaved text. */
  savedSince: number | null;
  /** When the last automatic check was asked for, or `null` if none was this session. */
  lastAutoAt: number | null;
  visible: boolean;
  checkRunning: boolean;
  hasReadySource: boolean;
  connection: ConnectionState;
  /** An automatic check failed and no manual one has worked since. */
  stopped: boolean;
  claims: readonly { state: ClaimStatus; updated_at: string; checked_at: string | null }[];
  /** When the last check ended, or `null` if none has. */
  lastCheckFinishedAt: string | null;
  /** How many results the last check left out because the text changed while it ran. */
  lastCheckDiscarded: number;
  /** The `lastCheckFinishedAt` that an automatic check was already asked for after, or `null`. */
  followedCheck: string | null;
}

const WANTING_A_CHECK: readonly ClaimStatus[] = ['unchecked', 'needs_rechecking', 'unsupported'];

type Claim = AutoCheckInputs['claims'][number];

const isWanting = (claim: Claim) => WANTING_A_CHECK.includes(claim.state);

/**
 * Whether a finished check read the claim and nothing has changed it since.
 *
 * Whatever state the check left it in: a claim read as not factual stays `unchecked`.
 */
export function readAndUnchanged(claim: Claim): boolean {
  return claim.checked_at !== null && new Date(claim.updated_at).getTime() <= new Date(claim.checked_at).getTime();
}

/**
 * Whether a claim changed since it was last checked, and has no judgement that stands.
 *
 * A claim edited while a check ran was not judged by it, so its own moment of
 * judgement is what counts; the end of the check is only the stand-in for a
 * claim that has never been judged.
 */
export function wantsCheck(claim: Claim, finishedAt: string | null): boolean {
  if (!isWanting(claim)) return false;
  const since = claim.checked_at ?? finishedAt;
  return since === null || new Date(claim.updated_at).getTime() > new Date(since).getTime();
}

/** The last check left results out, and no check was asked for since: whatever it missed is due once. */
function discardsToRetry({ lastCheckFinishedAt, lastCheckDiscarded, followedCheck, claims }: AutoCheckInputs): boolean {
  return lastCheckDiscarded > 0 && lastCheckFinishedAt !== followedCheck && claims.some((claim) => isWanting(claim) && !readAndUnchanged(claim));
}

/** Every condition for a check after a pause, in one place. */
export function shouldAutoCheck(inputs: AutoCheckInputs): boolean {
  const { now, savedSince, lastAutoAt } = inputs;
  if (savedSince === null || now - savedSince < AUTO_CHECK_QUIET_MS) return false;
  if (lastAutoAt !== null && now - lastAutoAt < AUTO_CHECK_INTERVAL_MS) return false;
  if (!inputs.visible || inputs.checkRunning || inputs.stopped) return false;
  if (!inputs.hasReadySource || inputs.connection !== 'present') return false;
  return discardsToRetry(inputs) || inputs.claims.some((claim) => wantsCheck(claim, inputs.lastCheckFinishedAt));
}

/** Milliseconds until the time conditions can hold, or `null` while text is unsaved. */
export function autoCheckDelay({ now, savedSince, lastAutoAt }: Pick<AutoCheckInputs, 'now' | 'savedSince' | 'lastAutoAt'>): number | null {
  if (savedSince === null) return null;
  const quiet = savedSince + AUTO_CHECK_QUIET_MS - now;
  const spaced = lastAutoAt === null ? 0 : lastAutoAt + AUTO_CHECK_INTERVAL_MS - now;
  return Math.max(quiet, spaced, 0);
}
