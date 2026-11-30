/** What the traces say, in the words a writer uses, and numbers set for reading. */
import type { CallOutcome, OperationStatus, OperationSummary, RetryType } from '@/api/traces';

const KIND_NAMES = new Map<string, string>([
  ['draft_article', 'Draft'],
  ['check_claims', 'Claim check'],
  ['propose_edits', 'Fix comments'],
  ['revise_article', 'Revise article'],
  ['review_article', 'Review'],
  ['test_connection', 'Connection test'],
]);

/** What an operation was. A kind a later version adds is shown as stored. */
export function kindName(kind: string): string {
  return KIND_NAMES.get(kind) ?? kind;
}

export const STATUS_NAMES: Readonly<Record<OperationStatus, string>> = {
  running: 'Running',
  succeeded: 'Done',
  failed: 'Failed',
  cancelled: 'Stopped',
};

/** What the server records as the error of work the writer stopped: it is recorded as failed, and never as cancelled. */
const STOPPED_BY_THE_WRITER = new Set(['Cancelled', 'Cancelled by the writer.']);

/** Whether a run that is recorded as failed was in fact stopped by the writer. */
export function stoppedByTheWriter(operation: Pick<OperationSummary, 'status' | 'error'>): boolean {
  return operation.status === 'failed' && operation.error !== null && STOPPED_BY_THE_WRITER.has(operation.error);
}

/** How an operation ended as the writer reads it: a run they stopped is stopped, not failed. */
export function statusOf(operation: Pick<OperationSummary, 'status' | 'error'>): OperationStatus {
  return stoppedByTheWriter(operation) ? 'cancelled' : operation.status;
}

export const OUTCOME_NAMES: Readonly<Record<CallOutcome, string>> = {
  accepted: 'Answered',
  invalid_json: 'The answer was not valid JSON',
  invalid_schema: 'The answer did not match the schema',
  truncated: 'The answer was cut off',
  refused: 'The model refused',
  timeout: 'Timed out',
  provider_error: 'The endpoint returned an error',
  rate_limited: 'The endpoint asked to slow down',
  cancelled: 'Stopped',
};

/** Why a call was made after another one failed. */
export const RETRY_NAMES: Readonly<Record<RetryType, string>> = {
  network: 'Retried after a network error',
  rate_limit: 'Retried after the endpoint asked to slow down',
  provider_error: 'Retried after an error from the endpoint',
  invalid_schema: 'Asked again, with what was wrong with the answer',
  content_repair: 'Asked again with a repair prompt',
};

const numbers = new Intl.NumberFormat('en');

export function formatCount(count: number): string {
  return numbers.format(count);
}

/** "18,203 in · 1,112 out". */
export function formatTokens(input: number, output: number): string {
  return `${formatCount(input)} in · ${formatCount(output)} out`;
}

/** "420 ms", "12.4 s", "2 min 5 s", "1 h 3 min". */
export function formatDuration(milliseconds: number): string {
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  // One decimal below a minute; a value that would round up to 60.0 is a minute.
  if (milliseconds < 59_950) return `${(milliseconds / 1000).toFixed(1)} s`;
  const seconds = Math.round(milliseconds / 1000);
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ${seconds % 60} s`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** "3 calls", "3 calls, 1 failed", "No calls". */
export function formatCalls(count: number, failed: number): string {
  if (count === 0) return 'No calls';
  const calls = `${count} ${count === 1 ? 'call' : 'calls'}`;
  return failed > 0 ? `${calls}, ${failed} failed` : calls;
}
