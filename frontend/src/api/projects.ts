/** Projects, their documents and the revisions of each. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type Project = Schemas['ProjectOut'];
export type NewProject = Schemas['CreateProjectRequest'];
export type Revision = Schemas['RevisionOut'];
export type RevisionDetail = Schemas['RevisionDetail'];
export type RevisionKind = Schemas['RevisionKind'];
export type RevisionDiff = Schemas['RevisionDiff'];
export type OpenedDocument = Schemas['OpenedDocument'];

/** A document as the server stores it: the editor's own JSON tree. */
export type StoredDocument = OpenedDocument['document'];

export interface DocumentSave {
  document: StoredDocument;
  /** The `etag` of the document this one was edited from. */
  baseEtag: string;
  /** The person pressed save: the server keeps a revision of its own for it. */
  checkpoint?: boolean;
  /** Overwrite what was saved elsewhere; the text it replaces stays in the history. */
  force?: boolean;
}

/** The document changed since `baseEtag`; nothing was written. */
export interface Conflict {
  status: 'conflict';
  detail: string;
  currentEtag: string;
  currentRevision: Revision;
}

export type SaveOutcome =
  | { status: 'saved'; etag: string; revision: Revision; savedAt: string; project: Project }
  | Conflict;

export type RestoreOutcome =
  | { status: 'restored'; document: StoredDocument; etag: string; revision: Revision; project: Project }
  | Conflict;

/** The server's refusal of a save or restore that was based on an out-of-date document. */
function conflictFrom(result: { response: Response; error?: unknown }): Conflict | null {
  if (result.response.status !== 409) return null;
  const body = result.error as Schemas['SaveConflict'] | undefined;
  if (!body?.current_etag) return null;
  return {
    status: 'conflict',
    detail: body.detail,
    currentEtag: body.current_etag,
    currentRevision: body.current_revision,
  };
}

/** The person's projects, most recently edited first. */
export async function listProjects(): Promise<Project[]> {
  return unwrap(await api.GET('/projects'));
}

/** With no document the server starts an empty one, and with no title it follows the document's first heading. */
export async function createProject(project: NewProject): Promise<Project> {
  return unwrap(await api.POST('/projects', { body: project }));
}

/** From now on the title stays as given, whatever the document says. */
export async function renameProject(projectId: string, title: string): Promise<Project> {
  return unwrap(
    await api.PATCH('/projects/{project_id}', {
      params: { path: { project_id: projectId } },
      body: { title },
    }),
  );
}

/** Deletes the project and every revision of it. */
export async function deleteProject(projectId: string): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}', { params: { path: { project_id: projectId } } }));
}

export async function openDocument(projectId: string): Promise<OpenedDocument> {
  return unwrap(
    await api.GET('/projects/{project_id}/document', { params: { path: { project_id: projectId } } }),
  );
}

/** A refusal because the document changed elsewhere comes back as a result: the caller has to choose what happens next. */
export async function saveDocument(projectId: string, save: DocumentSave): Promise<SaveOutcome> {
  const result = await api.PUT('/projects/{project_id}/document', {
    params: { path: { project_id: projectId } },
    body: {
      document: save.document,
      base_etag: save.baseEtag,
      checkpoint: save.checkpoint ?? false,
      force: save.force ?? false,
    },
  });
  const conflict = conflictFrom(result);
  if (conflict) return conflict;
  const saved = unwrap(result);
  return { status: 'saved', etag: saved.etag, revision: saved.revision, savedAt: saved.saved_at, project: saved.project };
}

/** Newest first, without documents. */
export async function listRevisions(projectId: string): Promise<Revision[]> {
  return unwrap(
    await api.GET('/projects/{project_id}/revisions', { params: { path: { project_id: projectId } } }),
  );
}

export async function getRevision(projectId: string, ordinal: number): Promise<RevisionDetail> {
  return unwrap(
    await api.GET('/projects/{project_id}/revisions/{ordinal}', {
      params: { path: { project_id: projectId, ordinal } },
    }),
  );
}

/** `null` clears the name. */
export async function nameRevision(
  projectId: string,
  ordinal: number,
  name: string | null,
): Promise<Revision> {
  return unwrap(
    await api.PATCH('/projects/{project_id}/revisions/{ordinal}', {
      params: { path: { project_id: projectId, ordinal } },
      body: { name },
    }),
  );
}

/** Makes the revision's document current again as a new revision; history is only added to. */
export async function restoreRevision(
  projectId: string,
  ordinal: number,
  baseEtag: string,
  force = false,
): Promise<RestoreOutcome> {
  const result = await api.POST('/projects/{project_id}/revisions/{ordinal}/restore', {
    params: { path: { project_id: projectId, ordinal } },
    body: { base_etag: baseEtag, force },
  });
  const conflict = conflictFrom(result);
  if (conflict) return conflict;
  const restored = unwrap(result);
  return {
    status: 'restored',
    document: restored.document,
    etag: restored.etag,
    revision: restored.revision,
    project: restored.project,
  };
}

/** What changed from the revision to `against`: another ordinal, or the current one. */
export async function diffRevision(
  projectId: string,
  ordinal: number,
  against: number | 'head' = 'head',
): Promise<RevisionDiff> {
  return unwrap(
    await api.GET('/projects/{project_id}/revisions/{ordinal}/diff', {
      params: { path: { project_id: projectId, ordinal }, query: { against } },
    }),
  );
}
