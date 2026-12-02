import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Project } from '@/api/projects';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { noContent, refusal, type RecordedRequest } from '@/test/backend';
import { plantBackup } from '@/test/backups';
import { article, articleOut, articleSummary, project } from '@/test/projects';

import { lastArticle, rememberArticle } from '../editor/lastArticle';

afterEach(() => vi.unstubAllGlobals());

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const NOTES = project({
  id: 'p-1',
  title: 'Notes on a failed retrieval eval',
  article_count: 3,
  source_count: 5,
  updated_at: ago(3),
});
const OVERLAP = project({
  id: 'p-2',
  title: 'Chunk overlap, a first look',
  article_count: 1,
  source_count: 0,
  updated_at: ago(60 * 24 * 30),
});

/** What the server answers with when a project is made: the project, and its first article. */
const createdAs = (id: string, title: string) =>
  new Response(JSON.stringify({ ...project({ id, title, article_count: 1 }), article: articleOut({ id: 'a-new', project_id: id }) }), { status: 201 });

type Routes = Parameters<typeof backendFor>[1];

/** A backend whose list reflects the renames and deletions that were sent to it. */
function projectsBackend(initial: Project[], extra: Routes = {}) {
  let list = initial;
  const byId = (id: string) => list.find((item) => item.id === id);
  const perProject = (id: string) => (request: RecordedRequest) => {
    if (request.method === 'DELETE') {
      list = list.filter((item) => item.id !== id);
      return noContent();
    }
    const renamed = { ...byId(id)!, title: (request.body as { title: string }).title };
    list = list.map((item) => (item.id === id ? renamed : item));
    return renamed;
  };
  return backendFor(WRITER, {
    '/projects': (request: RecordedRequest) =>
      request.method === 'GET'
        ? list
        : createdAs('p-new', 'Untitled'),
    ...Object.fromEntries(initial.map((item) => [`/projects/${item.id}`, perProject(item.id)])),
    ...extra,
  });
}

const row = (title: string) => screen.findByRole('link', { name: title }).then((link) => link.closest('li') as HTMLElement);

describe('the projects screen', () => {
  it('lists each project with its articles, its sources and when it changed', async () => {
    projectsBackend([NOTES, OVERLAP]);
    openApp('/projects');

    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).toHaveTextContent('3 articles · 5 sources · changed 3 minutes ago');
    expect(within(notes).getByRole('link', { name: 'Notes on a failed retrieval eval' })).toHaveAttribute('href', '/projects/p-1');
    expect(within(notes).getByRole('link', { name: 'Open Notes on a failed retrieval eval' })).toHaveAttribute('href', '/projects/p-1');
    expect(await row('Chunk overlap, a first look')).toHaveTextContent('1 article · 0 sources · changed last month');
  });

  it('says "1 source" for one, and shows no words, revisions or findings, which belong to the articles', async () => {
    projectsBackend([{ ...NOTES, source_count: 1 }]);
    openApp('/projects');

    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).toHaveTextContent('3 articles · 1 source');
    expect(notes).not.toHaveTextContent(/words|revision|contradicted|unsupported|recheck/i);
  });

  it('introduces itself and says a model is not needed to start', async () => {
    projectsBackend([NOTES]);
    openApp('/projects');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getByText(/A project holds the sources its articles share, and the articles themselves\./)).toBeInTheDocument();
    expect(screen.getByText(/Starting a project needs no model\./)).toBeInTheDocument();
  });

  it('invites a first project when there are none', async () => {
    projectsBackend([]);
    openApp('/projects');

    expect(await screen.findByRole('heading', { name: 'No projects yet' })).toBeInTheDocument();
    expect(screen.getByText('Start with an empty page. You can bring sources and a draft later.')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'New project' })).toHaveLength(2);
  });

  it('starts an empty project with one click and opens the editor of its first article', async () => {
    const backend = projectsBackend([NOTES]);
    openApp('/projects');

    await userEvent.click(await screen.findByRole('button', { name: 'New project' }));

    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects', body: {} });
    await waitFor(() => expect(address()).toBe('/projects/p-new/articles/a-new/editor'));
  });

  it('shows the button busy and sends one request however often it is clicked', async () => {
    let answer: (response: Response) => void = () => undefined;
    const backend = projectsBackend([NOTES], {
      '/projects': (request: RecordedRequest) =>
        request.method === 'GET'
          ? [NOTES]
          : new Promise<Response>((resolve) => (answer = resolve)),
    });
    openApp('/projects');
    const user = userEvent.setup();

    const start = await screen.findByRole('button', { name: 'New project' });
    await user.click(start);
    await user.click(start);
    await user.click(start);

    expect(screen.getByRole('button', { name: 'Creating…' })).toHaveAttribute('aria-disabled', 'true');
    expect(backend.commands).toHaveLength(1);

    await act(async () => answer(createdAs('p-new', 'Untitled')));
    await waitFor(() => expect(address()).toBe('/projects/p-new/articles/a-new/editor'));
  });

  it('says why no project was made and lets the person try again', async () => {
    let refused = true;
    const backend = projectsBackend([NOTES], {
      '/projects': (request: RecordedRequest) => {
        if (request.method === 'GET') return [NOTES];
        return refused ? refusal(503, 'busy') : createdAs('p-new', 'Untitled');
      },
    });
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'New project' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('The server is busy and nothing was changed.');
    expect(address()).toBe('/projects');
    refused = false;
    await user.click(screen.getByRole('button', { name: 'New project' }));
    await waitFor(() => expect(address()).toBe('/projects/p-new/articles/a-new/editor'));
    expect(backend.commands).toHaveLength(2);
  });

  it('renames a project in place, which leaves its articles as they are', async () => {
    const backend = projectsBackend([NOTES, OVERLAP]);
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    const field = screen.getByRole('textbox', { name: 'Name of Notes on a failed retrieval eval' });
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.type(field, 'Why six of ten passed{Enter}');

    expect(await row('Why six of ten passed')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({
      method: 'PATCH',
      path: '/projects/p-1',
      body: { title: 'Why six of ten passed' },
    });
    expect(screen.getByRole('button', { name: 'Rename Why six of ten passed' })).toHaveFocus();
  });

  it('renames with the Save button too', async () => {
    projectsBackend([NOTES]);
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    await user.type(screen.getByRole('textbox'), ' (draft)');
    await user.click(screen.getByRole('button', { name: 'Save' }));

    expect(await row('Notes on a failed retrieval eval (draft)')).toBeInTheDocument();
  });

  it('leaves the title alone on Escape and on Cancel', async () => {
    const backend = projectsBackend([NOTES]);
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    await user.type(screen.getByRole('textbox'), ' changed{Escape}');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(await row('Notes on a failed retrieval eval')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    await user.type(screen.getByRole('textbox'), ' changed');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(await row('Notes on a failed retrieval eval')).toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('sends nothing when the title was not changed', async () => {
    const backend = projectsBackend([NOTES]);
    openApp('/projects');

    await userEvent.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    await userEvent.type(screen.getByRole('textbox'), '{Enter}');

    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
  });

  it('shows the server\'s refusal beside the field and keeps what was typed', async () => {
    projectsBackend([NOTES], { '/projects/p-1': () => refusal(422, 'The title cannot be empty.') });
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    const field = screen.getByRole('textbox');
    await user.clear(field);
    await user.type(field, ' {Enter}');

    expect(await screen.findByRole('alert')).toHaveTextContent('The title cannot be empty.');
    expect(field).toHaveAccessibleDescription('The title cannot be empty.');
    expect(field).toBeInvalid();
    await user.type(field, 'x');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('asks before deleting, says what is lost, and does nothing on Cancel', async () => {
    const backend = projectsBackend([NOTES]);
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));

    const dialog = screen.getByRole('dialog', { name: 'Delete this project?' });
    expect(dialog).toHaveAccessibleDescription(
      'The articles, all of their versions, the sources, the claims and the comments are deleted. This cannot be undone.',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
    expect(await row('Notes on a failed retrieval eval')).toBeInTheDocument();
  });

  it('removes the row once the deletion is confirmed', async () => {
    const backend = projectsBackend([NOTES, OVERLAP]);
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await user.click(screen.getByRole('button', { name: 'Delete project' }));

    await waitFor(() =>
      expect(screen.queryByRole('link', { name: 'Notes on a failed retrieval eval' })).not.toBeInTheDocument(),
    );
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(await row('Chunk overlap, a first look')).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1' });
    expect(screen.getByRole('heading', { name: 'Projects' })).toHaveFocus();
  });

  it('forgets where the writer was last open, and what the browser kept for the articles, when their project is deleted', async () => {
    rememberArticle({ projectId: 'p-1', articleId: 'a-1' });
    plantBackup(WRITER.id, 'a-1', 'tab-x', { baseEtag: 'etag-0', document: article('Title', 'Unsaved.'), storedAt: '2026-03-01T09:00:00.000Z' });
    projectsBackend([NOTES, OVERLAP], { '/projects/p-1/articles': { articles: [articleSummary({ id: 'a-1' })] } });
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await user.click(screen.getByRole('button', { name: 'Delete project' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(lastArticle()).toBeNull();
    expect(Object.keys(localStorage).filter((key) => key.startsWith('groundscribe:unsaved:'))).toEqual([]);
  });

  it('keeps the row and says why when a deletion is refused', async () => {
    projectsBackend([NOTES], { '/projects/p-1': () => refusal(404, 'No such project.') });
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await user.click(screen.getByRole('button', { name: 'Delete project' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('No such project.');
    expect(screen.getByRole('link', { name: 'Notes on a failed retrieval eval' })).toBeInTheDocument();
  });

  it('says the list could not be loaded and offers to try again', async () => {
    let up = false;
    projectsBackend([], { '/projects': () => (up ? [NOTES] : refusal(500, 'Internal Server Error')) });
    openApp('/projects');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await row('Notes on a failed retrieval eval')).toBeInTheDocument();
  });
});
