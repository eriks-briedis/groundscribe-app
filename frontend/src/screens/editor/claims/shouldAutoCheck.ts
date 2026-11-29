import type { ClaimStatus } from '@/api/claims';

/** Quiet time, with the text saved, before a check starts by itself. */
export const AUTO_CHECK_QUIET_MS = 20_000;

/** A check starts by itself at most this often: the writer pays for every model call. */
export const AUTO_CHECK_INTERVAL_MS = 120_000;

export type ConnectionState = 'unknown' | 'present' | 'none';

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
  claims: readonly { state: ClaimStatus; updated_at: string }[];
  /** When the last check ended, or `null` if none has. */
  lastCheckFinishedAt: string | null;
}

const WANTING_A_CHECK: readonly ClaimStatus[] = ['unchecked', 'needs_rechecking', 'unsupported'];

/** Whether a claim changed since the last check ended, and has no judgement that stands. */
function wantsCheck(claim: AutoCheckInputs['claims'][number], finishedAt: string | null): boolean {
  if (!WANTING_A_CHECK.includes(claim.state)) return false;
  return finishedAt === null || new Date(claim.updated_at).getTime() > new Date(finishedAt).getTime();
}

/** Every condition for a check after a pause, in one place. */
export function shouldAutoCheck(inputs: AutoCheckInputs): boolean {
  const { now, savedSince, lastAutoAt } = inputs;
  if (savedSince === null || now - savedSince < AUTO_CHECK_QUIET_MS) return false;
  if (lastAutoAt !== null && now - lastAutoAt < AUTO_CHECK_INTERVAL_MS) return false;
  if (!inputs.visible || inputs.checkRunning || inputs.stopped) return false;
  if (!inputs.hasReadySource || inputs.connection !== 'present') return false;
  return inputs.claims.some((claim) => wantsCheck(claim, inputs.lastCheckFinishedAt));
}

/** Milliseconds until the time conditions can hold, or `null` while text is unsaved. */
export function autoCheckDelay({ now, savedSince, lastAutoAt }: Pick<AutoCheckInputs, 'now' | 'savedSince' | 'lastAutoAt'>): number | null {
  if (savedSince === null) return null;
  const quiet = savedSince + AUTO_CHECK_QUIET_MS - now;
  const spaced = lastAutoAt === null ? 0 : lastAutoAt + AUTO_CHECK_INTERVAL_MS - now;
  return Math.max(quiet, spaced, 0);
}
