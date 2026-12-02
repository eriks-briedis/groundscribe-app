import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { OPENED } from '@/test/editorScreen';
import { articleOut, articleSummary, project } from '@/test/projects';
import { heldUploads } from '@/test/sources';
import { dragOf } from '@/test/sourcesScreen';

import { take } from '../sources/pendingUploads';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});

afterEach(() => {
  vi.unstubAllGlobals();
  take('p-new');
});

const file = (name: string) => new File(['text'], name);

/** A server that makes `p-new` when asked, titled as asked, and then serves its sources. */
function startingBackend(create: (request: RecordedRequest) => unknown, uploads = heldUploads()) {
  const backend = backendFor(WRITER, {
    '/projects': (request: RecordedRequest) => (request.method === 'GET' ? [] : create(request)),
    '/projects/p-new': project({ id: 'p-new', title: 'Eval run notes' }),
    '/projects/p-new/articles': { articles: [articleSummary({ id: 'a-new', project_id: 'p-new', title: 'Eval run notes' })] },
    '/projects/p-new/articles/a-new/document': { ...OPENED, article: articleOut({ id: 'a-new', project_id: 'p-new', title: 'Eval run notes' }) },
    '/projects/p-new/sources': uploads.route,
  });
  return { backend, uploads };
}

const made = (request: RecordedRequest) => {
  const title = (request.body as { title?: string }).title ?? 'Untitled';
  const first = articleOut({ id: 'a-new', project_id: 'p-new', title });
  return new Response(JSON.stringify({ ...project({ id: 'p-new', title, article_count: 1 }), article: first }), { status: 201 });
};

describe('starting a project by dropping files', () => {
  it('shows an overlay that says what the drop does, while files are dragged over the page', async () => {
    startingBackend(made);
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.dragEnter(window, dragOf(file('eval-run-notes.md')));

    expect(screen.getByText('Drop to start a project with these files')).toBeInTheDocument();
  });

  it('does not show the overlay for dragged text', async () => {
    startingBackend(made);
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.dragEnter(window, { dataTransfer: { types: ['text/plain'], files: [] } });

    expect(screen.queryByText('Drop to start a project with these files')).not.toBeInTheDocument();
  });

  it('creates a project titled after the first file and opens its Sources screen', async () => {
    const { backend } = startingBackend(made);
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.drop(window, dragOf(file('eval-run-notes.md'), file('retrieval-results.csv')));

    await waitFor(() => expect(address()).toBe('/projects/p-new/sources'));
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects', body: { title: 'Eval run notes' } });
    expect(screen.queryByText('Drop to start a project with these files')).not.toBeInTheDocument();
  });

  it('sends the dropped files from the Sources screen, in order, once it opens', async () => {
    const { uploads } = startingBackend(made);
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.drop(window, dragOf(file('eval-run-notes.md'), file('retrieval-results.csv')));

    await waitFor(() => expect(uploads.held).toHaveLength(1));
    expect(uploads.held[0]?.name).toBe('eval-run-notes.md');
    await uploads.accept(0);
    await waitFor(() => expect(uploads.held).toHaveLength(2));
    expect(uploads.held[1]?.name).toBe('retrieval-results.csv');
    expect(take('p-new')).toEqual([]);
  });

  it('makes one project however many drops arrive while it is being made', async () => {
    let answer: (response: Response) => void = () => undefined;
    const { backend } = startingBackend(() => new Promise<Response>((resolve) => (answer = resolve)));
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.drop(window, dragOf(file('eval-run-notes.md')));
    fireEvent.drop(window, dragOf(file('retrieval-results.csv')));

    await waitFor(() => expect(backend.commands).toHaveLength(1));
    await new Promise((settle) => setTimeout(settle, 20));
    expect(backend.commands).toHaveLength(1);
    answer(made({ method: 'POST', path: '/projects', query: new URLSearchParams(), body: { title: 'Eval run notes' } }));
    await waitFor(() => expect(address()).toBe('/projects/p-new/sources'));
  });

  it('says why no project was made and stays on the list', async () => {
    startingBackend(() => refusal(503, 'busy'));
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.drop(window, dragOf(file('eval-run-notes.md')));

    expect(await screen.findByRole('alert')).toHaveTextContent('The server is busy and nothing was changed.');
    expect(address()).toBe('/projects');
    expect(take('p-new')).toEqual([]);
  });

  it('makes nothing for a drop that holds no files', async () => {
    const { backend } = startingBackend(made);
    openApp('/projects');
    await screen.findByRole('heading', { name: 'No projects yet' });

    fireEvent.drop(window, dragOf());
    await new Promise((settle) => setTimeout(settle, 20));

    expect(backend.commands).toHaveLength(0);
  });

  it('still starts an empty project with the New project button', async () => {
    const { backend } = startingBackend(made);
    openApp('/projects');

    await userEvent.click((await screen.findAllByRole('button', { name: 'New project' }))[0] as HTMLElement);

    expect(backend.commands[0]).toMatchObject({ body: {} });
    await waitFor(() => expect(address()).toBe('/projects/p-new/articles/a-new/editor'));
  });
});
