import type { Source } from '@/api/sources';
import { buildPath } from '@/app/router';
import type { TableOrigin } from '@/editor';

import { selectionSearch } from '../../sources/selection';

/** The files whose rows are passages of their own, so that the source can be opened at one. */
const ROW_ADDRESSED = new Set(['text/csv', 'text/tab-separated-values']);

/**
 * Where the source of a table is, for the line under it: the revision it was copied from, and for a CSV or TSV
 * file its first row. The rows of a pipe table count within the table, not the file, so a Markdown source is
 * opened at its start and the table is looked for there.
 */
export function sourceAddress(projectId: string, sources: readonly Source[], origin: TableOrigin): string {
  const source = sources.find(({ id }) => id === origin.sourceId);
  const row = source && ROW_ADDRESSED.has(source.media_type) && origin.rows.length > 0 ? Math.min(...origin.rows) : undefined;
  return `${buildPath('/projects/:projectId/sources', { projectId })}${selectionSearch(origin.sourceId, origin.sourceRevision, row)}`;
}
