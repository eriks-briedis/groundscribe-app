import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent, refusal } from '@/test/backend';
import { article, articleOut, project } from '@/test/projects';

import { createProject, deleteProject, getProject, listProjects, renameProject } from './projects';

afterEach(() => vi.unstubAllGlobals());

const DOCUMENT = article('Chunk overlap, a first look', 'Overlap helps.');

describe('projects', () => {
  it('lists the projects as the server ordered them', async () => {
    const list = [project({ id: 'p-2' }), project({ id: 'p-1' })];
    const backend = fakeBackend({ '/projects': list });

    await expect(listProjects()).resolves.toEqual(list);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects' });
  });

  it('reads one project', async () => {
    const backend = fakeBackend({ '/projects/p-1': project() });

    await expect(getProject('p-1')).resolves.toEqual(project());
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects/p-1' });
  });

  it('creates a project from an empty request and returns it with its first article', async () => {
    const created = { ...project({ id: 'p-new' }), article: articleOut({ id: 'a-new', project_id: 'p-new' }) };
    const backend = fakeBackend({
      '/projects': () => new Response(JSON.stringify(created), { status: 201 }),
    });

    await expect(createProject({})).resolves.toEqual(created);
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects', body: {} });
  });

  it('creates a project from a title and a document', async () => {
    const backend = fakeBackend({
      '/projects': () => new Response(JSON.stringify({ ...project(), article: articleOut() }), { status: 201 }),
    });

    await createProject({ title: 'Imported', document: DOCUMENT });

    expect(backend.commands[0]?.body).toEqual({ title: 'Imported', document: DOCUMENT });
  });

  it('renames a project', async () => {
    const renamed = project({ title: 'A new name' });
    const backend = fakeBackend({ '/projects/p%201': renamed });

    await expect(renameProject('p 1', 'A new name')).resolves.toEqual(renamed);
    expect(backend.commands[0]).toMatchObject({
      method: 'PATCH',
      path: '/projects/p%201',
      body: { title: 'A new name' },
    });
  });

  it('says why a title was refused', async () => {
    fakeBackend({ '/projects/p-1': () => refusal(422, 'The title cannot be empty.') });

    await expect(renameProject('p-1', ' ')).rejects.toMatchObject({
      status: 422,
      detail: 'The title cannot be empty.',
    });
  });

  it('deletes a project', async () => {
    const backend = fakeBackend({ '/projects/p-1': noContent() });

    await expect(deleteProject('p-1')).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1' });
  });

  it('fails for a project that is not this person\'s', async () => {
    fakeBackend({ '/projects/p-9': () => refusal(404, 'No such project.') });

    await expect(deleteProject('p-9')).rejects.toMatchObject({ status: 404, detail: 'No such project.' });
  });
});
