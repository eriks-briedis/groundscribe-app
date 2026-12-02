/** Projects: the sources their articles share, and the articles themselves (see `articles.ts`). */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type Project = Schemas['ProjectOut'];
export type NewProject = Schemas['CreateProjectRequest'];
/** A project just made, with the article it starts with. */
export type CreatedProject = Schemas['CreatedProject'];

/** The person's projects, most recently edited first. */
export async function listProjects(): Promise<Project[]> {
  return unwrap(await api.GET('/projects'));
}

export async function getProject(projectId: string): Promise<Project> {
  return unwrap(await api.GET('/projects/{project_id}', { params: { path: { project_id: projectId } } }));
}

/** With no document the server starts an empty first article; without a title the project's name follows the title of its first article until the project is renamed. */
export async function createProject(project: NewProject): Promise<CreatedProject> {
  return unwrap(await api.POST('/projects', { body: project }));
}

/** The project's name only; its articles keep theirs. A project that is renamed no longer follows its first article. */
export async function renameProject(projectId: string, title: string): Promise<Project> {
  return unwrap(
    await api.PATCH('/projects/{project_id}', {
      params: { path: { project_id: projectId } },
      body: { title },
    }),
  );
}

/** Deletes the project with its sources and every article. */
export async function deleteProject(projectId: string): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}', { params: { path: { project_id: projectId } } }));
}
