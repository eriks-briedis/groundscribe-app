import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Project } from '@/api/projects';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { noContent, refusal, type RecordedRequest } from '@/test/backend';
import { project } from '@/test/projects';

afterEach(() => vi.unstubAllGlobals());

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const NOTES = project({
  id: 'p-1',
  title: 'Notes on a failed retrieval eval',
  revision_ordinal: 18,
  word_count: 1240,
  updated_at: ago(3),
});
const OVERLAP = project({
  id: 'p-2',
  title: 'Chunk overlap, a first look',
  revision_ordinal: 2,
  word_count: 1,
  updated_at: ago(60 * 24 * 30),
});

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
        : new Response(JSON.stringify(project({ id: 'p-new', title: 'Untitled' })), { status: 201 }),
    ...Object.fromEntries(initial.map((item) => [`/projects/${item.id}`, perProject(item.id)])),
    '/projects/p-new/document': () => refusal(404, 'No such project.'),
    ...extra,
  });
}

const row = (title: string) => screen.findByRole('link', { name: title }).then((link) => link.closest('li') as HTMLElement);

describe('the projects screen', () => {
  it('lists each project with its revision, size and when it was edited', async () => {
    projectsBackend([NOTES, OVERLAP]);
    openApp('/projects');

    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).toHaveTextContent('revision 18 · 1240 words · edited 3 minutes ago');
    expect(within(notes).getByRole('link', { name: 'Notes on a failed retrieval eval' })).toHaveAttribute(
      'href',
      '/projects/p-1/editor',
    );
    expect(within(notes).getByRole('link', { name: 'Open Notes on a failed retrieval eval' })).toHaveAttribute(
      'href',
      '/projects/p-1/editor',
    );
    expect(await row('Chunk overlap, a first look')).toHaveTextContent(
      'revision 2 · 1 word · edited last month',
    );
  });

  it('puts the number of sources first when there are any, and says "1 source" for one', async () => {
    projectsBackend([{ ...NOTES, source_count: 5 }, { ...OVERLAP, source_count: 1 }]);
    openApp('/projects');

    expect(await row('Notes on a failed retrieval eval')).toHaveTextContent(
      '5 sources · revision 18 · 1240 words · edited 3 minutes ago',
    );
    expect(await row('Chunk overlap, a first look')).toHaveTextContent(
      '1 source · revision 2 · 1 word · edited last month',
    );
  });

  it('leaves sources out of the line when there are none', async () => {
    projectsBackend([NOTES]);
    openApp('/projects');

    const meta = (await row('Notes on a failed retrieval eval')).querySelector('.project-row__meta');
    expect(meta).toHaveTextContent(/^revision 18 · 1240 words · edited 3 minutes ago$/);
  });

  it('introduces itself and says a model is not needed to start', async () => {
    projectsBackend([NOTES]);
    openApp('/projects');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getByText(/One article per project, with its sources, versions and findings\./)).toBeInTheDocument();
    expect(screen.getByText(/Starting a project needs no model\./)).toBeInTheDocument();
  });

  it('shows no sources and no findings for a project that has neither', async () => {
    projectsBackend([NOTES]);
    openApp('/projects');

    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).not.toHaveTextContent(/source|contradicted|unsupported|recheck/i);
  });

  it('shows the open findings of a project, each with its icon and its words, and leaves out the ones that are zero', async () => {
    projectsBackend([
      project({ ...NOTES, source_count: 5, findings: { contradicted: 1, unsupported: 2, needs_rechecking: 3 } }),
      project({ ...OVERLAP, findings: { contradicted: 0, unsupported: 1, needs_rechecking: 0 } }),
    ]);
    openApp('/projects');

    const notes = await row('Notes on a failed retrieval eval');
    expect(within(notes).getByText('1 contradicted')).toBeInTheDocument();
    expect(within(notes).getByText('2 unsupported')).toBeInTheDocument();
    expect(within(notes).getByText('3 to recheck')).toBeInTheDocument();
    expect(notes.querySelectorAll('.badge svg').length).toBe(3);
    const overlap = await row('Chunk overlap, a first look');
    expect(overlap).toHaveTextContent('1 unsupported');
    expect(overlap).not.toHaveTextContent(/contradicted|recheck/);
  });

  it('does not say there are no findings for a project with sources and none open', async () => {
    projectsBackend([project({ ...NOTES, source_count: 3 })]);
    openApp('/projects');

    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).toHaveTextContent('3 sources');
    expect(notes).not.toHaveTextContent(/findings|contradicted|unsupported|recheck/i);
  });

  it('invites a first project when there are none', async () => {
    projectsBackend([]);
    openApp('/projects');

    expect(await screen.findByRole('heading', { name: 'No projects yet' })).toBeInTheDocument();
    expect(screen.getByText('Start with an empty page. You can bring sources and a draft later.')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'New project' })).toHaveLength(2);
  });

  it('starts an empty project with one click and opens it', async () => {
    const backend = projectsBackend([NOTES]);
    openApp('/projects');

    await userEvent.click(await screen.findByRole('button', { name: 'New project' }));

    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects', body: {} });
    await waitFor(() => expect(address()).toBe('/projects/p-new/editor'));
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

    await act(async () => answer(new Response(JSON.stringify(project({ id: 'p-new' })), { status: 201 })));
    await waitFor(() => expect(address()).toBe('/projects/p-new/editor'));
  });

  it('says why no project was made and lets the person try again', async () => {
    let refused = true;
    const backend = projectsBackend([NOTES], {
      '/projects': (request: RecordedRequest) => {
        if (request.method === 'GET') return [NOTES];
        return refused
          ? refusal(503, 'busy')
          : new Response(JSON.stringify(project({ id: 'p-new' })), { status: 201 });
      },
    });
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'New project' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('The server is busy and nothing was changed.');
    expect(address()).toBe('/projects');
    refused = false;
    await user.click(screen.getByRole('button', { name: 'New project' }));
    await waitFor(() => expect(address()).toBe('/projects/p-new/editor'));
    expect(backend.commands).toHaveLength(2);
  });

  it('renames a project in place', async () => {
    const backend = projectsBackend([NOTES, OVERLAP]);
    openApp('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    const field = screen.getByRole('textbox', { name: 'Title of Notes on a failed retrieval eval' });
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
      'The article, all of its versions, its sources, its claims and its comments are deleted. This cannot be undone.',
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
