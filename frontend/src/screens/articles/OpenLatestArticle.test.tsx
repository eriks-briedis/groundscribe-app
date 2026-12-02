import { screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal } from '@/test/backend';
import { articleSummary, project } from '@/test/projects';

beforeEach(() => localStorage.clear());

afterEach(() => vi.unstubAllGlobals());

const NEWEST = articleSummary({ id: 'a-2', title: 'Chunk overlap, a first look' });
const OLDER = articleSummary({ id: 'a-1', title: 'Notes on a failed retrieval eval' });

/** The articles of `p-1` as the server lists them: the one saved last first. */
const withArticles = (...articles: ReturnType<typeof articleSummary>[]) =>
  backendFor(WRITER, { '/projects/p-1': project(), '/projects/p-1/articles': { articles } });

describe('an address from before a project held several articles', () => {
  it.each(['editor', 'versions', 'export', 'draft'])('sends /%s to the same screen of the article saved last', async (screenName) => {
    withArticles(NEWEST, OLDER);
    openApp(`/projects/p-1/${screenName}`);

    await waitFor(() => expect(address()).toBe(`/projects/p-1/articles/a-2/${screenName}`));
  });

  it('keeps the query string', async () => {
    withArticles(NEWEST, OLDER);
    openApp('/projects/p-1/editor?table=t-1');

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-2/editor?table=t-1'));
  });

  it('replaces the old address in the history instead of adding to it', async () => {
    withArticles(NEWEST);
    const before = window.history.length;
    openApp('/projects/p-1/export');

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-2/export'));
    expect(window.history.length).toBe(before);
  });

  it('goes to the project\'s page when it has no article', async () => {
    withArticles();
    openApp('/projects/p-1/editor?table=t-1');

    await waitFor(() => expect(address()).toBe('/projects/p-1'));
  });

  it('is the page that is not found for a project that is not there', async () => {
    backendFor(WRITER, { '/projects/p-1/articles': () => refusal(404, 'No such project.') });
    openApp('/projects/p-1/editor');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/editor');
  });

  it('says the project could not be opened, with a way to try again', async () => {
    backendFor(WRITER, { '/projects/p-1/articles': () => refusal(500, 'Internal Server Error') });
    openApp('/projects/p-1/versions');

    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Internal Server Error');
  });
});
