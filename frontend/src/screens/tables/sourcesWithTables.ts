import type { Source } from '@/api/sources';

/** The media types of the files whose tables a writer can choose from: CSV, TSV and Markdown. */
const WITH_TABLES = new Set(['text/csv', 'text/tab-separated-values', 'text/markdown']);

/** Whether a source may have tables to choose from: a file of one of those kinds that was read, and is evidence, not a draft. */
export const mayHaveTables = (source: Source): boolean =>
  source.role === 'source' && source.revision.status === 'ready' && WITH_TABLES.has(source.media_type);
