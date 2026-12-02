/** Sources: files and pasted text a writer supplies for the project's articles to draw on, and what was read from them. */
import type { components } from '@contracts/api-types';

import { api, apiUrl, request, unwrap } from './client';

type Schemas = components['schemas'];

export type Source = Schemas['SourceOut'];
export type SourceDetail = Schemas['SourceDetail'];
export type SourceRevision = Schemas['SourceRevisionOut'];
export type SourceRole = Schemas['SourceRole'];
export type SourceChanges = Schemas['SourceChanges'];
export type SourceText = Schemas['SourceText'];
export type LocatorKind = Schemas['LocatorKind'];
export type Segment = Schemas['SegmentOut'];
export type SegmentPage = Schemas['SegmentPage'];
export type SearchHit = Schemas['SearchHit'];

export interface SegmentRequest {
  offset?: number;
  limit?: number;
  /** A segment's ordinal: the page is centred on it and `offset` is ignored. */
  around?: number;
}

const root = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/sources`;

const item = (projectId: string, sourceId: string) => `${root(projectId)}/${encodeURIComponent(sourceId)}`;

/** Oldest first, each with its current revision. */
export async function listSources(projectId: string): Promise<Source[]> {
  return unwrap(await api.GET('/projects/{project_id}/sources', { params: { path: { project_id: projectId } } }));
}

/** Answers as soon as the file is stored; its text is read in the background. */
export async function uploadSource(projectId: string, file: File, role: SourceRole = 'source'): Promise<Source> {
  const form = new FormData();
  form.append('file', file);
  form.append('role', role);
  return request<Source>('POST', root(projectId), form);
}

/** Kept as a Markdown file called `name`. */
export async function pasteSource(
  projectId: string,
  text: { name: string; text: string; role?: SourceRole },
): Promise<Source> {
  return unwrap(
    await api.POST('/projects/{project_id}/sources/text', {
      params: { path: { project_id: projectId } },
      body: { name: text.name, text: text.text, role: text.role ?? 'source' },
    }),
  );
}

/** The source with every revision of it, newest first. */
export async function getSource(projectId: string, sourceId: string): Promise<SourceDetail> {
  return unwrap(
    await api.GET('/projects/{project_id}/sources/{source_id}', {
      params: { path: { project_id: projectId, source_id: sourceId } },
    }),
  );
}

export async function updateSource(
  projectId: string,
  sourceId: string,
  change: { name?: string; role?: SourceRole },
): Promise<Source> {
  return unwrap(
    await api.PATCH('/projects/{project_id}/sources/{source_id}', {
      params: { path: { project_id: projectId, source_id: sourceId } },
      body: change,
    }),
  );
}

/** Deletes the source with its revisions and passages. */
export async function deleteSource(projectId: string, sourceId: string): Promise<void> {
  unwrap(
    await api.DELETE('/projects/{project_id}/sources/{source_id}', {
      params: { path: { project_id: projectId, source_id: sourceId } },
    }),
  );
}

/** A new file for the same source: it becomes the current revision and the earlier ones are kept. */
export async function replaceSource(projectId: string, sourceId: string, file: File, name?: string): Promise<Source> {
  const form = new FormData();
  form.append('file', file);
  if (name !== undefined) form.append('name', name);
  return request<Source>('POST', `${item(projectId, sourceId)}/revisions`, form);
}

/** Reads the current revision again; refused with 409 when there is nothing to read again. */
export async function retrySource(projectId: string, sourceId: string): Promise<Source> {
  return unwrap(
    await api.POST('/projects/{project_id}/sources/{source_id}/retry', {
      params: { path: { project_id: projectId, source_id: sourceId } },
    }),
  );
}

/** A page of a revision's passages; 200 by default. */
export async function listSegments(
  projectId: string,
  sourceId: string,
  ordinal: number,
  page: SegmentRequest = {},
): Promise<SegmentPage> {
  return unwrap(
    await api.GET('/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/segments', {
      params: { path: { project_id: projectId, source_id: sourceId, ordinal }, query: page },
    }),
  );
}

/** The passages of a revision that are new or changed since the one before it; refused with 409 until it is read. */
export async function listSourceChanges(projectId: string, sourceId: string, ordinal: number): Promise<SourceChanges> {
  return unwrap(
    await api.GET('/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/changes', {
      params: { path: { project_id: projectId, source_id: sourceId, ordinal } },
    }),
  );
}

/** The whole extracted text of a revision; refused with 409 until it is read. */
export async function getSourceText(projectId: string, sourceId: string, ordinal: number): Promise<SourceText> {
  return unwrap(
    await api.GET('/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/text', {
      params: { path: { project_id: projectId, source_id: sourceId, ordinal } },
    }),
  );
}

/** Where the original of a revision is downloaded from: the server always answers it as an attachment. */
export function sourceDownloadUrl(projectId: string, sourceId: string, ordinal: number): string {
  return apiUrl(`${item(projectId, sourceId)}/revisions/${ordinal}/original`);
}

/** The passages that best match `q`, best first. */
export async function searchSources(projectId: string, q: string, limit?: number): Promise<SearchHit[]> {
  return unwrap(
    await api.GET('/projects/{project_id}/sources/search', {
      params: { path: { project_id: projectId }, query: { q, limit } },
    }),
  );
}
