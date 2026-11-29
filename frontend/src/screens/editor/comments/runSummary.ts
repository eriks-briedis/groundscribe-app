import type { LastEditRun } from '@/api/comments';

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/**
 * How a run that has ended went, in whole sentences. Each count is of comments, and a comment is in only one of them,
 * so each has its own sentence, left out when it is zero.
 */
export function summaryOf(run: LastEditRun): string {
  const parts: string[] = [];
  if (run.status === 'cancelled') parts.push('Stopped.');
  if (run.proposed > 0) parts.push(`${plural(run.proposed, 'edit was', 'edits were')} proposed.`);
  if (run.stale > 0) parts.push(`${plural(run.stale, 'comment', 'comments')} changed while the edit was being written, so ${run.stale === 1 ? 'it needs' : 'they need'} to be fixed again.`);
  if (run.failed > 0) parts.push(`${plural(run.failed, 'comment', 'comments')} could not be answered. Each card says why.`);
  if (run.skipped > 0) parts.push(`${plural(run.skipped, 'comment was', 'comments were')} left out because ${run.skipped === 1 ? 'it was' : 'they were'} reworded, answered or removed while the edits were being written.`);
  if (run.proposed + run.stale + run.failed + run.skipped === 0) parts.push('No edits were proposed.');
  return parts.join(' ');
}
