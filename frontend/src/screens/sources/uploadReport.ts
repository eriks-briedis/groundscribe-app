import type { Batch } from './useUploadQueue';

const files = (count: number) => (count === 1 ? '1 file' : `${count} files`);

/** What a run of files came to, once every one of them has either arrived or failed; before that, nothing. */
export function describeBatch(batch: Batch | null, failed: number): string | null {
  if (batch === null || batch.total === 0 || batch.added + failed < batch.total) return null;
  if (failed === 0) return `Added ${files(batch.added)}.`;
  if (batch.added === 0) return `No files added. ${failed} could not be added.`;
  return `Added ${files(batch.added)}. ${failed} could not be added.`;
}
