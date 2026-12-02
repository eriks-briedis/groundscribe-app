import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { ArticleSummary } from '@/api/articles';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { noContent, refusal, type RecordedRequest } from '@/test/backend';
import { articleOut, articleSummary, project } from '@/test/projects';
import { heldUploads } from '@/test/sources';
import { dragOf } from '@/test/sourcesScreen';

import { lastArticle, rememberArticle } from '../editor/lastArticle';
import { take } from '../sources/pendingUploads';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});

afterEach(() => {
  vi.unstubAllGlobals();
  take('p-1');
});

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const NOTES = articleSummary({ id: 'a-1', title: 'Notes on a failed retrieval eval', word_count: 1240, updated_at: ago(3) });
const OVERLAP = articleSummary({ id: 'a-2', title: 'Chunk overlap, a first look', word_count: 1, updated_at: ago(60 * 24 * 30) });

type Routes = Parameters<typeof backendFor>[1];

/** A server for project `p-1` whose list reflects the renames, copies and deletions that were sent to it. */
function projectBackend(initial: ArticleSummary[], extra: Routes = {}, sourceCount = 3) {
  let list = initial;
  let name = 'Retrieval evaluation';
  const perArticle = (id: string) => (request: RecordedRequest) => {
    if (request.method === 'DELETE') {
      list = list.filter((item) => item.id !== id);
      return noContent();
    }
    const renamed = { ...list.find((item) => item.id === id)!, title: (request.body as { title: string }).title };
    list = list.map((item) => (item.id === id ? renamed : item));
    return renamed;
  };
  return backendFor(WRITER, {
    '/projects/p-1': (request: RecordedRequest) => {
      if (request.method === 'PATCH') name = (request.body as { title: string }).title;
      return project({ title: name, article_count: list.length, source_count: sourceCount });
    },
    '/projects/p-1/articles': (request: RecordedRequest) =>
      request.method === 'GET' ? { articles: list } : new Response(JSON.stringify(articleOut({ id: 'a-new' })), { status: 201 }),
    ...Object.fromEntries(initial.map((item) => [`/projects/p-1/articles/${item.id}`, perArticle(item.id)])),
    '/projects/p-1/articles/a-1/duplicate': () => {
      list = [...list, articleSummary({ id: 'a-copy', title: 'Notes on a failed retrieval eval (copy)' })];
      return new Response(JSON.stringify(articleOut({ id: 'a-copy' })), { status: 201 });
    },
    ...extra,
  });
}

const row = (title: string) => screen.findByRole('link', { name: title }).then((link) => link.closest('li') as HTMLElement);

describe('the project page', () => {
  it('names the project, lists its articles with their size and when they changed, and links to the editor', async () => {
    projectBackend([NOTES, OVERLAP]);
    openApp('/projects/p-1');

    expect(await screen.findByRole('heading', { level: 1, name: 'Retrieval evaluation' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Articles' })).toBeInTheDocument();
    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).toHaveTextContent('1240 words · changed 3 minutes ago');
    expect(within(notes).getByRole('link', { name: 'Notes on a failed retrieval eval' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(within(notes).getByRole('link', { name: 'Open Notes on a failed retrieval eval' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(await row('Chunk overlap, a first look')).toHaveTextContent('1 word · changed last month');
    expect(document.title).toBe('Retrieval evaluation · GroundScribe');
  });

  it('shows the header of the project, with no article', async () => {
    projectBackend([NOTES]);
    openApp('/projects/p-1');

    await screen.findByRole('heading', { level: 1, name: 'Retrieval evaluation' });
    const header = screen.getByRole('navigation', { name: 'Project' }).closest('header') as HTMLElement;
    expect(within(header).getByRole('link', { name: 'Retrieval evaluation' })).toHaveAttribute('href', '/projects/p-1');
    expect(within(header).getByRole('link', { name: 'Articles' })).toHaveAttribute('aria-current', 'page');
    expect(within(header).queryByRole('link', { name: 'Editor' })).not.toBeInTheDocument();
    expect(within(header).queryByRole('button', { name: 'Switch article' })).not.toBeInTheDocument();
  });

  it('says nothing of comments and claims for an article that has none, and says what is open for one that has', async () => {
    projectBackend([
      NOTES,
      articleSummary({ ...OVERLAP, open_comment_count: 3, findings: { contradicted: 1, unsupported: 2, needs_rechecking: 0 } }),
    ]);
    openApp('/projects/p-1');

    const notes = await row('Notes on a failed retrieval eval');
    expect(notes).not.toHaveTextContent(/comment|contradicted|unsupported|recheck/i);
    const overlap = await row('Chunk overlap, a first look');
    expect(within(overlap).getByText('3 open comments')).toBeInTheDocument();
    expect(within(overlap).getByText('1 contradicted')).toBeInTheDocument();
    expect(within(overlap).getByText('2 unsupported')).toBeInTheDocument();
    expect(overlap.querySelectorAll('.badge svg').length).toBe(2);
    expect(overlap).not.toHaveTextContent('recheck');
  });

  it('says how many marked claims have not been checked yet', async () => {
    const unchecked = (count: number) => ({ unchecked: count, evidence_linked: 0, needs_rechecking: 0, unsupported: 0, contradicted: 0, resolved: 0 });
    projectBackend([articleSummary({ ...NOTES, claim_summary: unchecked(1) }), articleSummary({ ...OVERLAP, claim_summary: unchecked(2) })]);
    openApp('/projects/p-1');

    expect(await row('Notes on a failed retrieval eval')).toHaveTextContent('1 claim to check');
    expect(await row('Chunk overlap, a first look')).toHaveTextContent('2 claims to check');
  });

  it('says "1 open comment" for one', async () => {
    projectBackend([articleSummary({ ...NOTES, open_comment_count: 1 })]);
    openApp('/projects/p-1');

    expect(await row('Notes on a failed retrieval eval')).toHaveTextContent('1 open comment');
  });

  it('summarises the sources, links to the Sources page and does not call a source that no article uses a problem', async () => {
    projectBackend([NOTES], {}, 3);
    openApp('/projects/p-1');

    const sources = (await screen.findByRole('heading', { level: 2, name: 'Sources' })).closest('section') as HTMLElement;
    expect(sources).toHaveTextContent('3 sources');
    expect(within(sources).getByRole('link', { name: 'Open Sources' })).toHaveAttribute('href', '/projects/p-1/sources');
    expect(within(sources).getByRole('button', { name: 'Add sources' })).toBeInTheDocument();
    expect(screen.getByRole('main')).not.toHaveTextContent(/unused|not used|every source|all of the sources/i);
  });

  it('says "1 source" for one and that there are none when there are none', async () => {
    projectBackend([NOTES], {}, 1);
    openApp('/projects/p-1');
    expect((await screen.findByRole('heading', { level: 2, name: 'Sources' })).closest('section')).toHaveTextContent('1 source');
  });

  it('says there are no sources yet', async () => {
    projectBackend([NOTES], {}, 0);
    openApp('/projects/p-1');
    expect((await screen.findByRole('heading', { level: 2, name: 'Sources' })).closest('section')).toHaveTextContent('No sources yet.');
  });

  it('hands files chosen with Add sources to the Sources page, which sends them', async () => {
    const uploads = heldUploads();
    projectBackend([NOTES], { '/projects/p-1/sources': uploads.route });
    openApp('/projects/p-1');
    const sources = (await screen.findByRole('heading', { level: 2, name: 'Sources' })).closest('section') as HTMLElement;

    const input = sources.querySelector<HTMLInputElement>('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, new File(['text'], 'eval-run-notes.md'));

    await waitFor(() => expect(address()).toBe('/projects/p-1/sources'));
    await waitFor(() => expect(uploads.held.map((file) => file.name)).toEqual(['eval-run-notes.md']));
  });

  it('hands files dropped on the page to the Sources page too', async () => {
    const uploads = heldUploads();
    projectBackend([NOTES], { '/projects/p-1/sources': uploads.route });
    openApp('/projects/p-1');
    await screen.findByRole('heading', { level: 1, name: 'Retrieval evaluation' });

    fireEvent.drop(window, dragOf(new File(['text'], 'retrieval-results.csv')));

    await waitFor(() => expect(address()).toBe('/projects/p-1/sources'));
    await waitFor(() => expect(uploads.held.map((file) => file.name)).toEqual(['retrieval-results.csv']));
  });

  it('invites a first article when there are none, with a button to make it', async () => {
    projectBackend([]);
    openApp('/projects/p-1');

    expect(await screen.findByRole('heading', { name: 'No articles yet.' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'New article' })).toHaveLength(2);
    expect(screen.queryByRole('list', { name: 'Articles' })).not.toBeInTheDocument();
  });

  it('starts an empty article with one click and opens its editor', async () => {
    const backend = projectBackend([NOTES]);
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'New article' }));

    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects/p-1/articles', body: {} });
    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-new/editor'));
  });

  it('says why no article was made and stays on the page', async () => {
    projectBackend([NOTES], {
      '/projects/p-1/articles': (request: RecordedRequest) => (request.method === 'GET' ? { articles: [NOTES] } : refusal(503, 'busy')),
    });
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'New article' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('The server is busy and nothing was changed.');
    expect(address()).toBe('/projects/p-1');
  });

  it('renames the project in place from its name, and the header follows', async () => {
    const backend = projectBackend([NOTES]);
    openApp('/projects/p-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Retrieval evaluation' }));
    const field = screen.getByRole('textbox', { name: 'Project name' });
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.type(field, 'Eval, second round{Enter}');

    expect(await screen.findByRole('heading', { level: 1, name: 'Eval, second round' })).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'PATCH', path: '/projects/p-1', body: { title: 'Eval, second round' } });
    const header = screen.getByRole('navigation', { name: 'Project' }).closest('header') as HTMLElement;
    expect(within(header).getByRole('link', { name: 'Eval, second round' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Eval, second round' })).toHaveFocus();
  });

  it('renames an article in place and leaves the project\'s name alone', async () => {
    const backend = projectBackend([NOTES, OVERLAP]);
    openApp('/projects/p-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    const field = screen.getByRole('textbox', { name: 'Title of Notes on a failed retrieval eval' });
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.type(field, 'Why six of ten passed{Enter}');

    expect(await row('Why six of ten passed')).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'PATCH', path: '/projects/p-1/articles/a-1', body: { title: 'Why six of ten passed' } });
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Retrieval evaluation');
    expect(screen.getByRole('button', { name: 'Rename Why six of ten passed' })).toHaveFocus();
  });

  it('shows the server\'s refusal of a title beside the field', async () => {
    projectBackend([NOTES], { '/projects/p-1/articles/a-1': () => refusal(422, 'The title cannot be empty.') });
    openApp('/projects/p-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename Notes on a failed retrieval eval' }));
    await user.type(screen.getByRole('textbox'), '{Backspace}{Enter}');

    expect(await screen.findByRole('alert')).toHaveTextContent('The title cannot be empty.');
  });

  it('duplicates an article, which then appears in the list', async () => {
    const backend = projectBackend([NOTES]);
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'Duplicate Notes on a failed retrieval eval' }));

    expect(await row('Notes on a failed retrieval eval (copy)')).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects/p-1/articles/a-1/duplicate' });
  });

  it('makes one copy however often the button is pressed while it is being made, and shows that on the button', async () => {
    let finish: (response: Response) => void = () => undefined;
    const held = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    const backend = projectBackend([NOTES], { '/projects/p-1/articles/a-1/duplicate': () => held });
    openApp('/projects/p-1');
    const user = userEvent.setup();

    const button = await screen.findByRole('button', { name: 'Duplicate Notes on a failed retrieval eval' });
    await user.click(button);
    await user.click(button);

    expect(button).toHaveTextContent('Duplicating…');
    expect(button).toHaveAttribute('aria-disabled', 'true');
    finish(new Response(JSON.stringify(articleOut({ id: 'a-copy' })), { status: 201 }));
    await waitFor(() => expect(button).toHaveTextContent('Duplicate'));
    expect(backend.commands.filter(({ path }) => path === '/projects/p-1/articles/a-1/duplicate')).toHaveLength(1);
  });

  it('makes one article for a double click on New article', async () => {
    const backend = projectBackend([NOTES]);
    openApp('/projects/p-1');

    await userEvent.dblClick(await screen.findByRole('button', { name: 'New article' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-new/editor'));
    expect(backend.commands.filter(({ method, path }) => method === 'POST' && path === '/projects/p-1/articles')).toHaveLength(1);
  });

  it('deletes once for a double click on the confirmation', async () => {
    const backend = projectBackend([NOTES, OVERLAP]);
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await userEvent.dblClick(screen.getByRole('button', { name: 'Delete article' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(backend.commands.filter(({ method }) => method === 'DELETE')).toHaveLength(1);
  });

  it('says so when the page could not be read again after a change, and reads it again on request', async () => {
    let up = true;
    projectBackend([NOTES], {
      '/projects/p-1/articles': (request: RecordedRequest) => {
        if (request.method === 'GET') return up ? { articles: [NOTES] } : refusal(500, 'Internal Server Error');
        return new Response(JSON.stringify(articleOut({ id: 'a-new' })), { status: 201 });
      },
      '/projects/p-1/articles/a-1/duplicate': () => {
        up = false;
        return new Response(JSON.stringify(articleOut({ id: 'a-copy' })), { status: 201 });
      },
    });
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'Duplicate Notes on a failed retrieval eval' }));

    const banner = await screen.findByText('This page could not be brought up to date.');
    expect(banner.closest('[role="alert"], .banner')).toHaveTextContent('Internal Server Error');
    up = true;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.queryByText('This page could not be brought up to date.')).not.toBeInTheDocument());
  });

  it('says why an article could not be duplicated', async () => {
    projectBackend([NOTES], { '/projects/p-1/articles/a-1/duplicate': () => refusal(404, 'No such article.') });
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'Duplicate Notes on a failed retrieval eval' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('No such article.');
  });

  it('asks before deleting an article, says what is lost and that the sources stay, and does nothing on Cancel', async () => {
    const backend = projectBackend([NOTES]);
    openApp('/projects/p-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));

    const dialog = screen.getByRole('dialog', { name: 'Delete this article?' });
    expect(dialog).toHaveAccessibleDescription(
      'The article, all of its versions, its claims and its comments are deleted. The project\'s sources stay. This cannot be undone.',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
    expect(await row('Notes on a failed retrieval eval')).toBeInTheDocument();
  });

  it('removes the row once the deletion is confirmed and puts the focus on the Articles heading', async () => {
    const backend = projectBackend([NOTES, OVERLAP]);
    openApp('/projects/p-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await user.click(screen.getByRole('button', { name: 'Delete article' }));

    await waitFor(() => expect(screen.queryByRole('link', { name: 'Notes on a failed retrieval eval' })).not.toBeInTheDocument());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(await row('Chunk overlap, a first look')).toBeInTheDocument();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/projects/p-1/articles/a-1' });
    expect(screen.getByRole('heading', { level: 2, name: 'Articles' })).toHaveFocus();
  });

  it('forgets the article it was last open when that article is deleted', async () => {
    rememberArticle({ projectId: 'p-1', articleId: 'a-1' });
    projectBackend([NOTES, OVERLAP]);
    openApp('/projects/p-1');

    await userEvent.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await userEvent.click(screen.getByRole('button', { name: 'Delete article' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(lastArticle()).toBeNull();
  });

  it('keeps the row and says why when a deletion is refused', async () => {
    projectBackend([NOTES], { '/projects/p-1/articles/a-1': () => refusal(404, 'No such article.') });
    openApp('/projects/p-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete Notes on a failed retrieval eval' }));
    await user.click(screen.getByRole('button', { name: 'Delete article' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('No such article.');
    expect(screen.getByRole('link', { name: 'Notes on a failed retrieval eval' })).toBeInTheDocument();
  });

  it('is the page that is not found for a project that is not there', async () => {
    backendFor(WRITER, {
      '/projects/p-1': () => refusal(404, 'No such project.'),
      '/projects/p-1/articles': () => refusal(404, 'No such project.'),
    });
    openApp('/projects/p-1');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('says the project could not be opened and offers to try again', async () => {
    let up = false;
    projectBackend([NOTES], { '/projects/p-1/articles': () => (up ? { articles: [NOTES] } : refusal(500, 'Internal Server Error')) });
    openApp('/projects/p-1');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await row('Notes on a failed retrieval eval')).toBeInTheDocument();
  });
});
