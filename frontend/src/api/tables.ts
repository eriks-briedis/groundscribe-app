/** Tables made from sources: what a source's tables hold, and how the article's tables stand against theirs. */
import type { components } from '@contracts/api-types';

import type { ArticleRef } from './articles';
import { api, unwrap } from './client';

type Schemas = components['schemas'];

/** A table of a source, for choosing which to build from. */
export type SourceTable = Schemas['SourceTableOut'];
export type SourceTablePage = Schemas['SourceTablePage'];
export type SourceRow = Schemas['SourceRowOut'];
/** A table of the saved article made from a source, and how it stands. */
export type TableLink = Schemas['TableLinkOut'];
/** What a table's chosen cells are in the source now. */
export type FreshTable = Schemas['FreshTableOut'];

/** The most rows the server answers with at once. */
export const SOURCE_TABLE_PAGE_SIZE = 500;

/** The tables of the source's newest revision that was read; none for a source that has none. */
export async function listSourceTables(projectId: string, sourceId: string): Promise<SourceTable[]> {
  const answer = unwrap(
    await api.GET('/projects/{project_id}/sources/{source_id}/tables', {
      params: { path: { project_id: projectId, source_id: sourceId } },
    }),
  );
  return answer.tables;
}

/** A page of one table's rows, in the source's order. */
export async function getSourceTable(projectId: string, sourceId: string, index: number, page: { offset?: number; limit?: number } = {}): Promise<SourceTablePage> {
  return unwrap(
    await api.GET('/projects/{project_id}/sources/{source_id}/tables/{index}', {
      params: { path: { project_id: projectId, source_id: sourceId, index }, query: page },
    }),
  );
}

/** Each table of the saved article that was made from a source, in article order. */
export async function listTableLinks(article: ArticleRef): Promise<TableLink[]> {
  const answer = unwrap(
    await api.GET('/projects/{project_id}/articles/{article_id}/tables', {
      params: { path: { project_id: article.projectId, article_id: article.articleId } },
    }),
  );
  return answer.tables;
}

/** The values the source has now for the rows and columns a table took, for updating it. */
export async function getFreshTable(article: ArticleRef, tableId: string): Promise<FreshTable> {
  return unwrap(
    await api.GET('/projects/{project_id}/articles/{article_id}/tables/{table_id}/fresh', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, table_id: tableId } },
    }),
  );
}
