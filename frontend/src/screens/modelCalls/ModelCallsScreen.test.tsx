import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { WRITER, address, backendFor, openApp } from '@/test/app';
import { noContent, refusal, type RecordedRequest } from '@/test/backend';
import { articleSummary, project } from '@/test/projects';
import { call, callDetail, operation, operationWithCalls, storedRequest } from '@/test/traces';
import { stubWindowWidth } from '@/test/windowWidth';

afterEach(() => vi.unstubAllGlobals());

const TITLE = 'Retrieval evaluation';
const ARTICLES = [articleSummary({ title: 'Notes on a failed retrieval eval' }), articleSummary({ id: 'a-2', title: 'A second look' })];

const RUNS = [
  operation({ id: 'op-3', kind: 'check_claims', job_id: 'job-3', call_count: 4, failed_call_count: 1, duration_ms: 31_000, input_tokens: 9_500, output_tokens: 800 }),
  operation({ id: 'op-2', kind: 'propose_edits', job_id: 'job-2', status: 'failed', error: 'The model endpoint did not answer.', duration_ms: 420, call_count: 1, failed_call_count: 1 }),
  operation({ id: 'op-1', kind: 'draft_article', job_id: 'job-1' }),
];

/** A project of two articles whose traces are `operations`, with pages of two, as the server pages them. */
function projectTraces(operations = RUNS, extra: Parameters<typeof backendFor>[1] = {}) {
  return backendFor(WRITER, {
    '/projects/p-1': project({ title: TITLE }),
    '/projects/p-1/articles': { articles: ARTICLES },
    '/projects/p-1/traces': (request: RecordedRequest) => {
      const job = request.query.get('job_id');
      const article = request.query.get('article_id');
      const kept = operations.filter((item) => (job === null || item.job_id === job) && (article === null || item.article_id === article));
      const start = request.query.get('before') === 'page-2' ? 2 : 0;
      return { operations: kept.slice(start, start + 2), next: start === 0 && kept.length > 2 ? 'page-2' : null };
    },
    ...extra,
  });
}

const heading = (name: string, level = 1) => screen.findByRole('heading', { name, level });
const table = () => screen.findByRole('table', { name: 'Model calls' });

describe('the model calls of a project', () => {
  it('lists each operation in plain words with when, how long, calls, tokens and how it ended', async () => {
    projectTraces();
    openApp('/projects/p-1/model-calls');

    await heading('Model calls');
    const rows = within(await table()).getAllByRole('row').slice(1);
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'Claim check' })).toHaveAttribute('href', '/projects/p-1/model-calls/op-3');
    expect(rows[0]).toHaveTextContent('31.0 s');
    expect(rows[0]).toHaveTextContent('4 calls, 1 failed');
    expect(rows[0]).toHaveTextContent('9,500 in · 800 out');
    expect(rows[0]).toHaveTextContent('Done');
    expect(rows[1]).toHaveTextContent('Fix comments');
    expect(rows[1]).toHaveTextContent('420 ms');
    expect(rows[1]).toHaveTextContent('Failed');
    expect(rows[1]).toHaveTextContent('The model endpoint did not answer.');
    expect(screen.getByRole('link', { name: 'Back to the project' })).toHaveAttribute('href', '/projects/p-1');
    expect(screen.getByRole('navigation', { name: 'Project' })).toBeInTheDocument();
  });

  it('shows a kind it does not know as it was stored, and a run that has not ended as running', async () => {
    projectTraces([operation({ id: 'op-9', kind: 'summarise_sources', status: 'running', duration_ms: null, completed_at: null })]);
    openApp('/projects/p-1/model-calls');

    const row = (await within(await table()).findByRole('link', { name: 'summarise_sources' })).closest('tr');
    expect(row).toHaveTextContent('Running');
  });

  it('says so when nothing was ever recorded', async () => {
    projectTraces([]);
    openApp('/projects/p-1/model-calls');

    expect(await heading('No model calls yet', 2)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete traces' })).not.toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });

  it('loads the next page on request and puts the keyboard on the first row it brought in', async () => {
    const backend = projectTraces();
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Load more' }));

    await waitFor(() => expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(4));
    expect(backend.requests.filter(({ path }) => path === '/projects/p-1/traces').map(({ query }) => query.get('before'))).toEqual([null, 'page-2']);
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('link', { name: 'Draft' })).toHaveFocus());
  });

  it('can load more again after a reload overtook a page that was on its way', async () => {
    let release: (page: unknown) => void = () => undefined;
    const held = new Promise((resolve) => {
      release = resolve;
    });
    let heldOnce = false;
    const backend = projectTraces(RUNS, {
      '/projects/p-1/traces': (request: RecordedRequest) => {
        if (request.query.get('before') === 'page-2' && !heldOnce) {
          heldOnce = true;
          return held;
        }
        return request.query.get('before') === 'page-2'
          ? { operations: RUNS.slice(2), next: null }
          : { operations: RUNS.slice(0, 2), next: 'page-2' };
      },
    });
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Load more' }));
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    release({ operations: RUNS.slice(2), next: null });

    const more = await screen.findByRole('button', { name: 'Load more' });
    await waitFor(() => expect(more).not.toHaveAttribute('aria-disabled'));
    await user.click(more);
    await waitFor(() => expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(4));
    expect(backend.requests.filter(({ path }) => path === '/projects/p-1/traces').map(({ query }) => query.get('before'))).toEqual([null, 'page-2', null, 'page-2']);
  });

  it('keeps the rows it has and says why when the next page cannot be read', async () => {
    let calls = 0;
    projectTraces(RUNS, {
      '/projects/p-1/traces': () => (calls++ === 0 ? { operations: RUNS.slice(0, 2), next: 'page-2' } : refusal(422, 'That is not a place in the list.')),
    });
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Load more' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('That is not a place in the list.');
    expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(3);
  });

  it('says why it could not be read, and tries again', async () => {
    let failing = true;
    projectTraces(RUNS, { '/projects/p-1/traces': () => (failing ? refusal(500, 'Something went wrong on the server.') : { operations: RUNS, next: null }) });
    openApp('/projects/p-1/model-calls');

    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong on the server.');
    failing = false;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await table()).toBeInTheDocument();
  });

  it('is not found for a project that is not the person\'s', async () => {
    backendFor(WRITER, { '/projects/p-9': () => refusal(404, 'No such project.') });
    openApp('/projects/p-9/model-calls');

    expect(await heading('Page not found')).toBeInTheDocument();
  });

  it('becomes a stack of cards at a phone width', async () => {
    stubWindowWidth(390);
    projectTraces();
    openApp('/projects/p-1/model-calls');

    const cards = await screen.findByRole('list', { name: 'Model calls' });
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    const first = within(cards).getAllByRole('listitem')[0] as HTMLElement;
    expect(within(first).getByRole('link', { name: 'Claim check' })).toBeInTheDocument();
    expect(first).toHaveTextContent('4 calls, 1 failed · 9,500 in · 800 out');
  });
});

describe('the model calls of one run', () => {
  it('keeps the list to the job and says so, with a way back to all of them', async () => {
    const backend = projectTraces();
    openApp('/projects/p-1/model-calls?job=job-1');
    const user = userEvent.setup();

    expect(await screen.findByText(/Showing the model calls of one run\./)).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Draft' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Claim check' })).not.toBeInTheDocument();
    expect(backend.requests.find(({ path }) => path === '/projects/p-1/traces')?.query.get('job_id')).toBe('job-1');
    expect(screen.queryByRole('button', { name: 'Delete traces' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: 'Show all' }));

    expect(address()).toBe('/projects/p-1/model-calls');
    expect(await screen.findByRole('link', { name: 'Claim check' })).toBeInTheDocument();
    expect(screen.queryByText(/Showing the model calls of one run\./)).not.toBeInTheDocument();
  });

  it.each(['Cancelled', 'Cancelled by the writer.'])('reads a run the writer stopped as stopped, not as a failure (%s)', async (error) => {
    projectTraces([operation({ id: 'op-5', kind: 'draft_article', status: 'failed', error })]);
    openApp('/projects/p-1/model-calls');

    const row = (await within(await table()).findByRole('link', { name: 'Draft' })).closest('tr');
    expect(row).toHaveTextContent('Stopped');
    expect(row).not.toHaveTextContent('Failed');
    expect(row).not.toHaveTextContent(error);
  });

  it('says in a sentence when the run made no model call', async () => {
    projectTraces();
    openApp('/projects/p-1/model-calls?job=job-without-calls');

    expect(await screen.findByText('No model calls were recorded for this run.')).toBeInTheDocument();
    expect(screen.getByText(/A check with nothing to judge asks no model/)).toBeInTheDocument();
    expect(screen.getByText(/Showing the model calls of one run\./)).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Show all' })).toHaveLength(2);
  });
});

describe('the model calls of one article', () => {
  const WORKED = [
    operation({ id: 'op-4', kind: 'draft_article', job_id: 'job-4', article_id: 'a-2' }),
    operation({ id: 'op-3', kind: 'check_claims', job_id: 'job-3', article_id: 'a-1' }),
    operation({ id: 'op-2', kind: 'draft_article', job_id: 'job-2', article_id: null }),
    operation({ id: 'op-1', kind: 'draft_article', job_id: 'job-1', article_id: 'a-gone' }),
  ];
  const everything = () => ({ operations: WORKED, next: null });
  const kind = (name: string) => within(screen.getByRole('table', { name: 'Model calls' })).getByRole('link', { name });
  const belonging = (row: HTMLElement | null) => row?.querySelector('.operation__belongs')?.textContent ?? null;

  it('says on each row which article the work was for, and nothing for work that is not an article\'s or whose article is gone', async () => {
    projectTraces(WORKED, { '/projects/p-1/traces': everything });
    openApp('/projects/p-1/model-calls');

    await table();
    const rows = within(screen.getByRole('table', { name: 'Model calls' })).getAllByRole('row').slice(1);
    expect(belonging(rows[0] as HTMLElement)).toBe('A second look');
    expect(belonging(rows[1] as HTMLElement)).toBe('Notes on a failed retrieval eval');
    expect(belonging(rows[2] as HTMLElement)).toBeNull();
    expect(belonging(rows[3] as HTMLElement)).toBeNull();
    expect(rows[3]).not.toHaveTextContent('a-gone');
  });

  it('is still a list when the titles of the articles cannot be read', async () => {
    projectTraces(WORKED, { '/projects/p-1/traces': everything, '/projects/p-1/articles': () => refusal(500, 'Something went wrong on the server.') });
    openApp('/projects/p-1/model-calls');

    await table();
    expect(kind('Claim check').closest('tr')).not.toHaveTextContent('Notes on a failed retrieval eval');
    expect(screen.queryByRole('combobox', { name: 'Article' })).not.toBeInTheDocument();
  });

  it('keeps the list to the article that is chosen, in the address too, and to all of them again', async () => {
    const backend = projectTraces(WORKED);
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    const choice = await screen.findByRole('combobox', { name: 'Article' });
    expect(within(choice).getAllByRole('option').map((option) => option.textContent)).toEqual(['All articles', 'Notes on a failed retrieval eval', 'A second look']);
    await user.selectOptions(choice, 'A second look');

    await waitFor(() => expect(address()).toBe('/projects/p-1/model-calls?article=a-2'));
    expect(await screen.findByRole('combobox', { name: 'Article' })).toHaveValue('a-2');
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Claim check' })).not.toBeInTheDocument());
    expect(kind('Draft')).toBeInTheDocument();
    expect(backend.requests.filter(({ path }) => path === '/projects/p-1/traces').map(({ query }) => query.get('article_id'))).toEqual([null, 'a-2']);
    expect(screen.queryByRole('button', { name: 'Delete traces' })).not.toBeInTheDocument();

    await user.selectOptions(screen.getByRole('combobox', { name: 'Article' }), 'All articles');

    await waitFor(() => expect(address()).toBe('/projects/p-1/model-calls'));
    expect(await screen.findByRole('link', { name: 'Claim check' })).toBeInTheDocument();
  });

  it('keeps the run too when the article is changed, and drops both with "Show all"', async () => {
    const backend = projectTraces(WORKED);
    openApp('/projects/p-1/model-calls?job=job-3&article=a-1');
    const user = userEvent.setup();

    expect(await screen.findByRole('combobox', { name: 'Article' })).toHaveValue('a-1');
    expect(await screen.findByRole('link', { name: 'Claim check' })).toBeInTheDocument();
    const query = backend.requests.find(({ path }) => path === '/projects/p-1/traces')?.query;
    expect([query?.get('job_id'), query?.get('article_id')]).toEqual(['job-3', 'a-1']);

    await user.selectOptions(screen.getByRole('combobox', { name: 'Article' }), 'All articles');
    await waitFor(() => expect(address()).toBe('/projects/p-1/model-calls?job=job-3'));

    await user.click(await screen.findByRole('link', { name: 'Show all' }));
    expect(address()).toBe('/projects/p-1/model-calls');
  });

  it('says so when the article has no model calls yet', async () => {
    projectTraces();
    openApp('/projects/p-1/model-calls?article=a-2');

    expect(await screen.findByText('No model calls for this article yet')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Article' })).toHaveValue('a-2');
  });

  it('does not pretend that an article that is not in the project is all of them', async () => {
    projectTraces();
    openApp('/projects/p-1/model-calls?article=a-9');

    const choice = await screen.findByRole('combobox', { name: 'Article' });
    expect(choice).toHaveValue('a-9');
    expect(within(choice).getByRole('option', { name: 'An article that is not in this project' })).toBeInTheDocument();
  });

  it('leads back to the editor of the article it is kept to', async () => {
    projectTraces();
    openApp('/projects/p-1/model-calls?article=a-1');

    expect(await screen.findByRole('link', { name: 'Back to editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
  });

  it('leads back to the project, not to an editor that is not there, for an article that is not in it', async () => {
    projectTraces();
    openApp('/projects/p-1/model-calls?article=a-9');

    expect(await screen.findByRole('link', { name: 'Back to the project' })).toHaveAttribute('href', '/projects/p-1');
    expect(screen.queryByRole('link', { name: 'Back to editor' })).not.toBeInTheDocument();
  });

  it('keeps the article through an operation and a call: the way back, the breadcrumbs, the rows and the links to calls', async () => {
    const operations = [operation({ id: 'op-1', kind: 'propose_edits', article_id: 'a-1' })];
    projectTraces(operations, {
      '/projects/p-1/traces/op-1': operationWithCalls([call({ id: 'c-1' })], { id: 'op-1', kind: 'propose_edits' }),
      '/projects/p-1/traces/op-1/calls/c-1': callDetail({ call: call({ id: 'c-1' }) }),
    });
    openApp('/projects/p-1/model-calls?article=a-1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('link', { name: 'Fix comments' }));
    expect(address()).toBe('/projects/p-1/model-calls/op-1?article=a-1');
    expect(await screen.findByRole('link', { name: 'Back to editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(within(screen.getByRole('navigation', { name: 'Breadcrumb' })).getByRole('link', { name: 'Model calls' })).toHaveAttribute('href', '/projects/p-1/model-calls?article=a-1');

    await user.click(screen.getByRole('link', { name: 'Call 1' }));
    expect(address()).toBe('/projects/p-1/model-calls/op-1/calls/c-1?article=a-1');
    expect(await screen.findByRole('link', { name: 'Back to editor' })).toBeInTheDocument();
    const crumbs = within(screen.getByRole('navigation', { name: 'Breadcrumb' }));
    expect(crumbs.getByRole('link', { name: 'Fix comments' })).toHaveAttribute('href', '/projects/p-1/model-calls/op-1?article=a-1');
    expect(crumbs.getByRole('link', { name: 'Model calls' })).toHaveAttribute('href', '/projects/p-1/model-calls?article=a-1');
  });

  it('keeps the article when "Show all" drops the run', async () => {
    projectTraces(WORKED);
    openApp('/projects/p-1/model-calls?job=job-3&article=a-1');

    await userEvent.click(await screen.findByRole('link', { name: 'Show all' }));

    expect(address()).toBe('/projects/p-1/model-calls?article=a-1');
  });

  it('says the list is kept to one article, with a way out, when the titles of the articles cannot be read', async () => {
    projectTraces(WORKED, { '/projects/p-1/articles': () => refusal(500, 'Something went wrong on the server.') });
    openApp('/projects/p-1/model-calls?article=a-1');

    expect(await screen.findByText(/Showing the model calls of one article\./)).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: 'Article' })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('link', { name: 'Show all articles' }));
    expect(address()).toBe('/projects/p-1/model-calls');
  });

  it('tells articles of the same title apart in the choice', async () => {
    projectTraces(WORKED, {
      '/projects/p-1/articles': { articles: [articleSummary({ id: 'a-1', title: 'Untitled', updated_at: '2026-03-01T10:00:00Z' }), articleSummary({ id: 'a-2', title: 'Untitled', updated_at: '2026-03-02T09:30:00Z' })] },
    });
    openApp('/projects/p-1/model-calls');

    const labels = within(await screen.findByRole('combobox', { name: 'Article' })).getAllByRole('option').map((option) => option.textContent);
    expect(new Set(labels).size).toBe(3);
    expect(labels[1]).toMatch(/^Untitled · changed /);
  });
});

describe('deleting the traces of a project', () => {
  it('says what goes and what stays, then deletes and reads the list again', async () => {
    let kept = RUNS;
    const backend = projectTraces(RUNS, {
      '/projects/p-1/traces': (request: RecordedRequest) => {
        if (request.method === 'DELETE') {
          kept = [];
          return noContent();
        }
        return { operations: kept, next: null };
      },
    });
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete traces' }));

    const dialog = await screen.findByRole('dialog', { name: 'Delete the traces of this project?' });
    expect(dialog).toHaveAccessibleDescription(expect.stringContaining('Your articles, sources, claims and comments are not touched.'));
    expect(dialog).toHaveAccessibleDescription(expect.stringContaining('Work that is still running keeps its record until it ends.'));
    await user.click(within(dialog).getByRole('button', { name: 'Delete traces' }));

    expect(await screen.findByText('The traces were deleted.')).toBeInTheDocument();
    expect(await heading('No model calls yet', 2)).toBeInTheDocument();
    expect(backend.commands.map(({ method, path }) => `${method} ${path}`)).toEqual(['DELETE /projects/p-1/traces']);
  });

  it('leaves everything as it was when the person cancels', async () => {
    const backend = projectTraces();
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete traces' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands).toEqual([]);
  });

  it("shows the server's refusal in the dialog and keeps it open", async () => {
    projectTraces(RUNS, {
      '/projects/p-1/traces': (request: RecordedRequest) => (request.method === 'DELETE' ? refusal(409, 'The traces could not be deleted.') : { operations: RUNS, next: null }),
    });
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete traces' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete traces' }));

    expect(await within(screen.getByRole('dialog')).findByText('The traces could not be deleted.')).toBeInTheDocument();
  });
});

/** An operation with a first attempt that failed, a retry of it, and a second call that was answered. */
const WITH_RETRY = operationWithCalls(
  [
    call({ id: 'c-1', outcome: 'rate_limited', input_tokens: 0, output_tokens: 0, error_message: 'The endpoint asked for a pause.', duration_ms: 300 }),
    call({ id: 'c-2', parent_call_id: 'c-1', attempt_ordinal: 2, retry_type: 'rate_limit', cached_input_tokens: 12_000, reasoning_tokens: 800 }),
    call({ id: 'c-3', template_id: 'claims.judge', connection_name: null }),
  ],
  { id: 'op-1', kind: 'check_claims' },
);

describe('one operation', () => {
  const open = (served = WITH_RETRY, path = '/projects/p-1/model-calls/op-1') => {
    projectTraces(RUNS, { '/projects/p-1/traces/op-1': served });
    openApp(path);
  };

  it('shows what it was and what its calls add up to, under a way back to the list', async () => {
    open();

    expect(await heading('Claim check')).toBeInTheDocument();
    const crumbs = screen.getByRole('navigation', { name: 'Breadcrumb' });
    expect(within(crumbs).getByRole('link', { name: 'Model calls' })).toHaveAttribute('href', '/projects/p-1/model-calls');
    expect(crumbs).toHaveTextContent('Claim check');
    expect(screen.getByRole('main')).toHaveTextContent('3 calls, 1 failed');
    expect(screen.getByRole('main')).toHaveTextContent('18,203 in · 1,112 out');
  });

  it('puts a retry under the call it retries, with the reason in words', async () => {
    open();

    const first = (await screen.findByRole('link', { name: 'Call 1' })).closest('li') as HTMLElement;
    expect(first).toHaveTextContent('The endpoint asked to slow down');
    expect(first).toHaveTextContent('The endpoint asked for a pause.');
    const retries = within(first).getByRole('list', { name: 'Calls made because Call 1 failed' });
    const retry = within(retries).getByRole('link', { name: 'Call 2' }).closest('li') as HTMLElement;
    expect(retry).toHaveTextContent('Retried after the endpoint asked to slow down');
    expect(retry).toHaveTextContent('Answered');
    expect(retry).toHaveTextContent('12,000 of the input cached');
    expect(retry).toHaveTextContent('800 of the output spent reasoning');
    expect(retry).toHaveTextContent('model-a · Main connection · draft.article 3');
    const second = screen.getByRole('link', { name: 'Call 3' }).closest('li') as HTMLElement;
    expect(second).toHaveTextContent('connection removed or not saved');
    expect(second).toHaveTextContent('claims.judge');
    expect(screen.getByRole('link', { name: 'Call 2' })).toHaveAttribute('href', '/projects/p-1/model-calls/op-1/calls/c-2');
  });

  it('says why an operation failed', async () => {
    open(operationWithCalls([], { id: 'op-1', status: 'failed', error: 'The model endpoint did not answer.' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('The model endpoint did not answer.');
    expect(screen.getByText('No calls were recorded for this operation.')).toBeInTheDocument();
  });

  it('says that a run the writer stopped was stopped, without an error banner', async () => {
    open(operationWithCalls([call()], { id: 'op-1', status: 'failed', error: 'Cancelled by the writer.' }));

    expect(await screen.findByText('Stopped')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText('It stopped with an error.')).not.toBeInTheDocument();
  });

  it('says that a run that is still going may have more calls, and reads it again on request', async () => {
    const running = operationWithCalls([call()], { id: 'op-1', status: 'running', duration_ms: null, completed_at: null });
    const backend = projectTraces(RUNS, { '/projects/p-1/traces/op-1': running });
    openApp('/projects/p-1/model-calls/op-1');

    await userEvent.click(await screen.findByRole('button', { name: 'Refresh' }));

    await waitFor(() => expect(backend.requests.filter(({ path }) => path === '/projects/p-1/traces/op-1')).toHaveLength(2));
    expect(screen.getByRole('main')).toHaveTextContent('Still running');
  });

  it('says there is no such operation, in the server\'s words, with a way back', async () => {
    projectTraces(RUNS, { '/projects/p-1/traces/op-9': () => refusal(404, 'No such operation.') });
    openApp('/projects/p-1/model-calls/op-9');

    expect(await heading('No such operation.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to the model calls' })).toHaveAttribute('href', '/projects/p-1/model-calls');
  });

  it('goes from the list to an operation and back with the browser', async () => {
    projectTraces(RUNS, { '/projects/p-1/traces/op-3': { ...WITH_RETRY, id: 'op-3' } });
    openApp('/projects/p-1/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('link', { name: 'Claim check' }));
    expect(await heading('Claim check')).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/model-calls/op-3');

    window.history.back();
    expect(await table()).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/model-calls');
  });
});

describe('one call', () => {
  const PATH = '/projects/p-1/model-calls/op-1/calls/c-1';
  const OPERATION = operationWithCalls([call({ id: 'c-0' }), call({ id: 'c-1' })], { id: 'op-1', kind: 'propose_edits' });

  function open(detail = callDetail({ call: call({ id: 'c-1' }) }), path = PATH) {
    projectTraces(RUNS, { '/projects/p-1/traces/op-1': OPERATION, '/projects/p-1/traces/op-1/calls/c-1': detail });
    openApp(path);
  }

  it('says which call it is, of which operation, with the model, the template, the tokens and the time', async () => {
    open(callDetail({ call: call({ id: 'c-1', cached_input_tokens: 12_000, reasoning_tokens: 800, duration_ms: 12_400 }) }));

    expect(await heading('Call 2')).toBeInTheDocument();
    const crumbs = screen.getByRole('navigation', { name: 'Breadcrumb' });
    expect(within(crumbs).getByRole('link', { name: 'Fix comments' })).toHaveAttribute('href', '/projects/p-1/model-calls/op-1');
    const facts = within(screen.getByRole('main')).getAllByRole('term').map((term) => `${term.textContent}: ${term.nextElementSibling?.textContent}`);
    expect(facts).toEqual([
      'Model: model-a (openai_chat)',
      'Connection: Main connection',
      'Prompt template: draft.article, version 3',
      'Tokens: 18,203 in · 1,112 out',
      'Served from the cache: 12,000 of the input tokens',
      'Spent reasoning: 800 of the output tokens',
      expect.stringMatching(/^Started: /),
      'Took: 12.4 s',
    ]);
  });

  it('shows the request as the messages it sent, each under its role, and the answer as text', async () => {
    open();

    const messages = await screen.findByRole('list', { name: 'Messages sent' });
    const [system, user] = within(messages).getAllByRole('listitem');
    expect(system).toHaveTextContent('System');
    expect(system).toHaveTextContent('You write articles from sources.');
    expect(user).toHaveTextContent('User');
    expect(user).toHaveTextContent('Write about the retrieval suite.');
    expect(screen.getByRole('heading', { name: 'Request', level: 2 })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'What the model answered', level: 3 })).toBeInTheDocument();
    expect(screen.getByText('The suite passed 6 of 10 tests.')).toBeInTheDocument();
    expect(screen.getByText('Nothing was read from the answer as data: it is prose, or it could not be read.')).toBeInTheDocument();
  });

  it('shows the answer read as data, formatted', async () => {
    open(callDetail({ call: call({ id: 'c-1', has_parsed_response: true }), parsed_response: { verdict: 'ready', notes: [] } }));

    expect(await screen.findByText(/"verdict": "ready"/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'The answer read as data', level: 3 })).toBeInTheDocument();
  });

  it('keeps the schema, the settings and the variables behind buttons until they are asked for', async () => {
    open(callDetail({ request: storedRequest({ output_schema: { type: 'object', title: 'Verdict' } }) }));
    const user = userEvent.setup();

    expect(await screen.findByRole('button', { name: /Output schema/ })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText(/"title": "Verdict"/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Output schema/ }));
    expect(screen.getByText(/"title": "Verdict"/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Settings the call was made under/ }));
    expect(screen.getByText(/"max_output_tokens": 4096/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Template variables/ }));
    expect(screen.getByText(/"topic": "the retrieval suite"/)).toBeInTheDocument();
  });

  it('leaves out the schema where the request has none', async () => {
    open();

    await screen.findByRole('list', { name: 'Messages sent' });
    expect(screen.queryByRole('button', { name: /Output schema/ })).not.toBeInTheDocument();
  });

  it('turns the request into the JSON it was stored as, and back', async () => {
    open();
    const user = userEvent.setup();
    const raw = await screen.findAllByRole('button', { name: 'Raw JSON' });

    await user.click(raw[0] as HTMLElement);

    expect(screen.queryByRole('list', { name: 'Messages sent' })).not.toBeInTheDocument();
    expect(screen.getByText(/"rendered_prompt": "Write about the retrieval suite\."/)).toBeInTheDocument();
    expect(raw[0]).toHaveAttribute('aria-pressed', 'true');

    await user.click(raw[0] as HTMLElement);
    expect(screen.getByRole('list', { name: 'Messages sent' })).toBeInTheDocument();
  });

  it('shows the answer as the JSON text it is stored as, quoted', async () => {
    open(callDetail({ raw_response: 'Line one.\nLine "two".' }));
    const user = userEvent.setup();

    await user.click((await screen.findAllByRole('button', { name: 'Raw JSON' }))[1] as HTMLElement);

    expect(screen.getByText('"Line one.\\nLine \\"two\\"."')).toBeInTheDocument();
  });

  it('copies the text the block shows, and says so', async () => {
    open();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Copy what the model answered' }));

    expect(await screen.findByText('Copied.')).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe('The suite passed 6 of 10 tests.');
    await user.click(screen.getByRole('button', { name: 'Copy messages' }));
    expect(await navigator.clipboard.readText()).toBe('system:\nYou write articles from sources.\n\nuser:\nWrite about the retrieval suite.');
  });

  it('asks for Ctrl+C when the clipboard is not available', async () => {
    open();
    const user = userEvent.setup();
    await screen.findByRole('list', { name: 'Messages sent' });
    vi.stubGlobal('navigator', { platform: 'Linux x86_64', clipboard: { writeText: () => Promise.reject(new Error('denied')) } });

    await user.click(screen.getByRole('button', { name: 'Copy what the model answered' }));

    expect(await screen.findByText('Could not copy. The text is selected: press Ctrl+C.')).toBeInTheDocument();
  });

  it('shows a request stored as plain text, as the text, without a conversation', async () => {
    open(callDetail({ request: 'an older request, stored as one line' }));

    expect(await screen.findByRole('heading', { name: 'Request as stored', level: 3 })).toBeInTheDocument();
    expect(screen.getByText('an older request, stored as one line')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Messages sent' })).not.toBeInTheDocument();
  });

  it('shows a request with no messages as formatted JSON', async () => {
    open(callDetail({ request: { template_id: 'draft.article' } }));

    expect(await screen.findByRole('heading', { name: 'Request as stored', level: 3 })).toBeInTheDocument();
    expect(screen.getByText(/"template_id": "draft.article"/)).toBeInTheDocument();
  });

  it('says that a payload was cut off, and shows what was kept', async () => {
    open(callDetail({ request: '{"template_id": "draft.article", "messages": [{"role": "sys', truncated: { request: true, raw_response: true, parsed_response: false }, raw_response: 'The suite passed' }));

    expect(await screen.findByText(/"messages": \[\{"role": "sys/)).toBeInTheDocument();
    expect(screen.getAllByText('Only the first 2 MB was kept. The text stops where it was cut.')).toHaveLength(2);
    expect(screen.queryByRole('list', { name: 'Messages sent' })).not.toBeInTheDocument();
  });

  it('says that secrets were removed where a marker stands, and only there', async () => {
    open(callDetail({ request: storedRequest({ messages: [{ role: 'user', content: 'Use the key [REDACTED:api_key] to call.' }] }) }));

    const request = (await screen.findByRole('heading', { name: 'Messages' })).closest('section') as HTMLElement;
    expect(request).toHaveTextContent('Secrets were removed before this was stored.');
    expect(request).toHaveTextContent('Use the key [REDACTED:api_key] to call.');
    const answer = screen.getByRole('heading', { name: 'What the model answered' }).closest('section') as HTMLElement;
    expect(answer).not.toHaveTextContent('Secrets were removed');
  });

  it('says so when no answer came back, and when nothing was recorded', async () => {
    open(callDetail({ call: call({ id: 'c-1', outcome: 'timeout', error_message: 'The endpoint did not answer in time.' }), request: null, raw_response: null }));

    expect(await screen.findByText('No request was recorded for this call.')).toBeInTheDocument();
    expect(screen.getByText('No answer came back from the model.')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('The endpoint did not answer in time.');
    expect(screen.getByRole('main')).toHaveTextContent('Timed out');
  });

  it('shows an answer that is not text as formatted JSON, with no raw view to switch to', async () => {
    open(callDetail({ raw_response: { choices: [] } }));

    expect(await screen.findByText(/"choices": \[\]/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Raw JSON' })).toHaveLength(1);
  });

  it('says there is no such call', async () => {
    projectTraces(RUNS, {
      '/projects/p-1/traces/op-1': OPERATION,
      '/projects/p-1/traces/op-1/calls/c-9': () => refusal(404, 'No such model call.'),
    });
    openApp('/projects/p-1/model-calls/op-1/calls/c-9');

    expect(await heading('No such model call.')).toBeInTheDocument();
  });
});

describe('the model calls under Settings', () => {
  const ACCOUNT_RUNS = [
    operation({ id: 'op-5', kind: 'test_connection', project_id: null, job_id: null }),
    operation({ id: 'op-4', kind: 'draft_article', project_id: 'p-1' }),
    operation({ id: 'op-3', kind: 'check_claims', project_id: 'p-gone' }),
  ];

  function openSettings(extra: Parameters<typeof backendFor>[1] = {}) {
    return backendFor(WRITER, {
      '/settings/traces': { operations: ACCOUNT_RUNS, next: null },
      '/projects': [project({ id: 'p-1', title: TITLE })],
      ...extra,
    });
  }

  it('lists everything the person owns, and names the project of each, or that there is none', async () => {
    openSettings();
    openApp('/settings/model-calls');

    const rows = within(await table()).getAllByRole('row').slice(1);
    expect(rows[0]).toHaveTextContent('Connection test');
    expect(rows[0]).toHaveTextContent('No project');
    await waitFor(() => expect(rows[1]).toHaveTextContent(TITLE));
    expect(rows[2]).toHaveTextContent('A deleted project');
    expect(within(screen.getByRole('navigation', { name: 'Settings' })).getByRole('link', { name: 'Model calls' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('heading', { name: 'What is kept' })).toBeInTheDocument();
  });

  it('is still a list when the project titles cannot be read', async () => {
    openSettings({ '/projects': () => refusal(500, 'Something went wrong on the server.') });
    openApp('/settings/model-calls');

    const rows = within(await table()).getAllByRole('row').slice(1);
    expect(rows[0]).toHaveTextContent('No project');
    expect(rows[1]).not.toHaveTextContent('A deleted project');
  });

  it('opens an operation and a call under Settings, with the way back there', async () => {
    openSettings({
      '/settings/traces/op-1': WITH_RETRY,
      '/settings/traces/op-1/calls/c-2': callDetail({ call: call({ id: 'c-2' }) }),
    });
    openApp('/settings/model-calls/op-1');
    const user = userEvent.setup();

    expect(await heading('Claim check')).toBeInTheDocument();
    expect(within(screen.getByRole('navigation', { name: 'Breadcrumb' })).getByRole('link', { name: 'Model calls' })).toHaveAttribute('href', '/settings/model-calls');
    await user.click(screen.getByRole('link', { name: 'Call 2' }));

    expect(await heading('Call 2')).toBeInTheDocument();
    expect(address()).toBe('/settings/model-calls/op-1/calls/c-2');
    expect(await screen.findByRole('list', { name: 'Messages sent' })).toBeInTheDocument();
    expect(within(screen.getByRole('navigation', { name: 'Breadcrumb' })).getByRole('link', { name: 'Claim check' })).toHaveAttribute('href', '/settings/model-calls/op-1');
  });

  it('deletes all of the person\'s traces after saying that it includes deleted projects and tests', async () => {
    const backend = openSettings({ '/settings/traces': (request: RecordedRequest) => (request.method === 'DELETE' ? noContent() : { operations: ACCOUNT_RUNS, next: null }) });
    openApp('/settings/model-calls');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Delete all traces' }));

    const dialog = await screen.findByRole('dialog', { name: 'Delete all your traces?' });
    expect(dialog).toHaveAccessibleDescription(expect.stringContaining('including those of projects you deleted and tests of your model connection'));
    await user.click(within(dialog).getByRole('button', { name: 'Delete traces' }));

    expect(await screen.findByText('The traces were deleted.')).toBeInTheDocument();
    expect(backend.commands.map(({ method, path }) => `${method} ${path}`)).toEqual(['DELETE /settings/traces']);
  });
});
