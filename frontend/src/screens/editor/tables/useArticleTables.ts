import { useCallback, useEffect, useMemo, useRef } from 'react';

import type { ArticleRef } from '@/api/articles';
import type { Source } from '@/api/sources';
import { getFreshTable, listTableLinks, type FreshTable, type TableLink } from '@/api/tables';
import type { EditorTableLink, EditorTablePresentation } from '@/editor';

import type { ProjectSources } from '../../sources/useProjectSources';
import { useRefreshedList } from '../useRefreshedList';
import type { DocumentSaving } from '../useDocumentSaving';

interface Inputs {
  saving: DocumentSaving;
  sources: Pick<ProjectSources, 'sources' | 'loading'>;
}

export interface ArticleTables {
  /** The tables of the saved article that were made from a source, in article order. */
  links: readonly TableLink[];
  /** What the editor draws them with. */
  presentation: EditorTablePresentation;
}

interface Read {
  links: TableLink[];
  /** What the source says now for the tables that have cells changed by hand, by table id. */
  fresh: ReadonlyMap<string, FreshTable>;
}

const NONE: readonly TableLink[] = [];

/** What the source has for a cell, by the row number and the column name the table copied it from. */
function sourceSays(link: TableLink, fresh: FreshTable | undefined, row: number, column: number): string | null {
  const wantedRow = link.rows[row];
  const at = fresh?.columns.indexOf(link.columns[column] ?? '') ?? -1;
  return at < 0 ? null : (fresh?.rows.find((entry) => entry.row === wantedRow)?.cells[at] ?? null);
}

function linkOf(link: TableLink, fresh: FreshTable | undefined): EditorTableLink {
  return {
    state: link.state,
    rows: link.rows,
    columns: link.columns,
    gone: link.missing_rows.length > 0 || link.missing_columns.length > 0,
    changedByHand: link.changed_by_hand.map(({ row_index, column_index }) => ({ row: row_index, column: column_index, source: sourceSays(link, fresh, row_index, column_index) })),
  };
}

const nameOf = (sources: readonly Source[]) => Object.fromEntries(sources.map(({ id, name }) => [id, name]));

/**
 * How the tables of the article that were made from sources stand, as the server reads them from the saved
 * article. It is asked again after each save, and when a source was read again, since a table that is not
 * saved yet is not there to be read.
 */
export function useArticleTables(article: ArticleRef, { saving, sources }: Inputs): ArticleTables {
  const load = useCallback(async (): Promise<Read> => {
    const links = await listTableLinks(article);
    // What the source says where a cell was changed by hand is on the cell's pointer, so it is read for those tables.
    const pairs = await Promise.all(
      links
        .filter((link) => link.state !== 'source_removed' && link.changed_by_hand.length > 0)
        .map((link) => getFreshTable(article, link.table_id).then((fresh) => [link.table_id, fresh] as const, () => null)),
    );
    return { links, fresh: new Map(pairs.filter((pair) => pair !== null)) };
  }, [article]);
  const { list, refreshSoon } = useRefreshedList(load);

  const previousStatus = useRef(saving.status);
  useEffect(() => {
    if (saving.status === 'saved' && previousStatus.current !== 'saved') refreshSoon();
    previousStatus.current = saving.status;
  }, [saving.status, refreshSoon]);

  // A source that was read again may have changed the cells a table took.
  const readSources = sources.sources.filter((source) => source.revision.status === 'ready').map((source) => `${source.id}:${source.revision.ordinal}`).join();
  const known = useRef(readSources);
  useEffect(() => {
    if (known.current !== readSources) refreshSoon();
    known.current = readSources;
  }, [readSources, refreshSoon]);

  const links = list?.links ?? NONE;
  const presentation = useMemo<EditorTablePresentation>(
    () => ({
      sources: sources.loading ? null : nameOf(sources.sources),
      links: Object.fromEntries(links.map((link) => [link.table_id, linkOf(link, list?.fresh.get(link.table_id))])),
    }),
    [sources.loading, sources.sources, links, list?.fresh],
  );

  return { links, presentation };
}
