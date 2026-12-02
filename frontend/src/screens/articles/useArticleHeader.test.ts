import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, refusal, type RecordedRequest } from '@/test/backend';
import { articleOut, articleSummary, project } from '@/test/projects';

import { useArticleHeader } from './useArticleHeader';

afterEach(() => vi.unstubAllGlobals());

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };
const NOTES = articleSummary({ id: 'a-1', title: 'Notes on a failed retrieval eval' });
const OVERLAP = articleSummary({ id: 'a-2', title: 'Chunk overlap, a first look' });

function serve(extra: Record<string, unknown> = {}) {
  return fakeBackend({
    '/projects/p-1': project({ title: 'Retrieval evaluation' }),
    '/projects/p-1/articles': (request: RecordedRequest) =>
      request.method === 'GET' ? { articles: [OVERLAP, NOTES] } : new Response(JSON.stringify(articleOut({ id: 'a-new' })), { status: 201 }),
    ...extra,
  });
}

describe('useArticleHeader', () => {
  it('names the project and the article, and lists the project\'s articles with the open one marked', async () => {
    serve();
    const goTo = vi.fn();
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'editor', 'Notes title', goTo));

    await waitFor(() => expect(result.current.name).toBe('Retrieval evaluation'));
    expect(result.current.id).toBe('p-1');
    expect(result.current.article?.id).toBe('a-1');
    expect(result.current.article?.title).toBe('Notes title');
    await waitFor(() => expect(result.current.article?.switch.map((item) => item.label)).toEqual(['Chunk overlap, a first look', 'Notes on a failed retrieval eval', 'New article']));
    expect(result.current.article?.switch.map((item) => item.current)).toEqual([false, true, undefined]);
  });

  it('calls the open article by the title the screen gives, not the one the list had when it was read', async () => {
    serve();
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'editor', 'Notes title', undefined, 'Notes, renamed'));

    await waitFor(() => expect(result.current.article?.switch).toHaveLength(3));
    expect(result.current.article?.switch.map((item) => item.label)).toEqual(['Chunk overlap, a first look', 'Notes, renamed', 'New article']);
  });

  it('reads the project again when the open article\'s title changes, since its name may follow it', async () => {
    let name = 'Untitled';
    const backend = serve({ '/projects/p-1': () => project({ title: name }) });
    const { result, rerender } = renderHook(({ title }) => useArticleHeader(ARTICLE, 'editor', 'Notes', undefined, title), { initialProps: { title: 'Untitled' } });
    await waitFor(() => expect(result.current.name).toBe('Untitled'));

    name = 'Why six of ten passed';
    rerender({ title: 'Why six of ten passed' });

    await waitFor(() => expect(result.current.name).toBe('Why six of ten passed'));
    expect(backend.requests.filter(({ path }) => path === '/projects/p-1')).toHaveLength(2);
  });

  it('tells articles of one title apart by when they were changed', async () => {
    serve({
      '/projects/p-1/articles': {
        articles: [articleSummary({ id: 'a-1', title: 'Untitled', updated_at: '2026-03-01T10:00:00Z' }), articleSummary({ id: 'a-2', title: 'Untitled', updated_at: '2026-03-02T09:30:00Z' })],
      },
    });
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'editor', 'Untitled'));

    await waitFor(() => expect(result.current.article?.switch).toHaveLength(3));
    const labels = result.current.article?.switch.map((item) => item.label) ?? [];
    expect(labels[0]).toMatch(/^Untitled · changed /);
    expect(labels[0]).not.toBe(labels[1]);
  });

  it('reads the articles again when the menu is opened', async () => {
    let articles = [NOTES];
    serve({ '/projects/p-1/articles': () => ({ articles }) });
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'editor', 'Notes title'));
    await waitFor(() => expect(result.current.article?.switch).toHaveLength(2));

    articles = [OVERLAP, NOTES];
    act(() => result.current.article?.onSwitchOpen?.());

    await waitFor(() => expect(result.current.article?.switch).toHaveLength(3));
  });

  it('offers only a new article, and no name, until the project and its articles are known or when they cannot be read', async () => {
    serve({ '/projects/p-1': () => refusal(500, 'Internal Server Error'), '/projects/p-1/articles': () => refusal(500, 'Internal Server Error') });
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'editor', 'Notes title'));

    expect(result.current.name).toBe('');
    expect(result.current.article?.switch.map((item) => item.label)).toEqual(['New article']);
  });

  it('moves to the same screen of the article chosen', async () => {
    serve();
    const goTo = vi.fn();
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'versions', 'Notes title', goTo));
    await waitFor(() => expect(result.current.article?.switch).toHaveLength(3));

    act(() => result.current.article?.switch[0]?.onSelect?.());

    expect(goTo).toHaveBeenCalledWith('/projects/p-1/articles/a-2/versions');
  });

  it('makes an article from "New article" and opens its editor', async () => {
    const backend = serve();
    const goTo = vi.fn();
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'export', 'Notes title', goTo));
    await waitFor(() => expect(result.current.article?.switch).toHaveLength(3));

    act(() => result.current.article?.switch[2]?.onSelect?.());

    await waitFor(() => expect(goTo).toHaveBeenCalledWith('/projects/p-1/articles/a-new/editor'));
    expect(backend.commands[0]).toMatchObject({ method: 'POST', path: '/projects/p-1/articles', body: {} });
  });

  it('says why no article was made, and goes nowhere', async () => {
    serve({ '/projects/p-1/articles': (request: RecordedRequest) => (request.method === 'GET' ? { articles: [NOTES] } : refusal(503, 'busy')) });
    const goTo = vi.fn();
    const { result } = renderHook(() => useArticleHeader(ARTICLE, 'editor', 'Notes title', goTo));
    await waitFor(() => expect(result.current.article?.switch).toHaveLength(2));

    act(() => result.current.article?.switch[1]?.onSelect?.());

    await waitFor(() => expect(result.current.article?.problem).toMatch(/^The server is busy and nothing was changed\./));
    expect(goTo).not.toHaveBeenCalled();
  });
});
