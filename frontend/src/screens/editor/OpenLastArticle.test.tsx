import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal } from '@/test/backend';
import { OPENED, articleBackend } from '@/test/editorScreen';
import { ARTICLE, articleOut } from '@/test/projects';

import { lastArticle, rememberArticle } from './lastArticle';

beforeEach(() => {
  localStorage.clear();
});

describe('the start address', () => {
  it('goes to the list of projects when no article was opened yet', async () => {
    backendFor(WRITER);
    openApp('/');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(address()).toBe('/projects');
  });

  it('goes back into the article that was last open', async () => {
    rememberArticle(ARTICLE);
    articleBackend();
    const before = window.history.length;
    openApp('/');

    expect(await screen.findByRole('textbox', { name: 'Article' })).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/articles/a-1/editor');
    expect(window.history.length).toBe(before);
  });

  it('goes into the one article of the project that an earlier visit remembered, which has the project\'s id', async () => {
    localStorage.setItem('groundscribe:last-project', 'p-1');
    backendFor(WRITER, { '/projects/p-1/articles/p-1/document': { ...OPENED, article: articleOut({ id: 'p-1' }) } });
    openApp('/');

    expect(await screen.findByRole('textbox', { name: 'Article' })).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/articles/p-1/editor');
  });

  it('remembers the article it opened for the next start', async () => {
    articleBackend();
    openApp('/projects/p-1/articles/a-1/editor');
    await screen.findByRole('textbox', { name: 'Article' });

    expect(lastArticle()).toEqual(ARTICLE);
  });

  it('forgets an article that no longer exists, says so, and leads to the list', async () => {
    rememberArticle({ projectId: 'p-9', articleId: 'a-9' });
    backendFor(WRITER, { '/projects/p-9/articles/a-9/document': () => refusal(404, 'No such article.') });
    openApp('/');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(lastArticle()).toBeNull();
    await userEvent.click(screen.getByRole('link', { name: 'Go to your projects' }));

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(address()).toBe('/projects');
  });

  it('keeps the memory of another article when an article that was never remembered is not found', async () => {
    rememberArticle(ARTICLE);
    backendFor(WRITER, { '/projects/p-9/articles/a-9/document': () => refusal(404, 'No such article.') });
    openApp('/projects/p-9/articles/a-9/editor');

    await screen.findByRole('heading', { name: 'Page not found' });

    expect(lastArticle()).toEqual(ARTICLE);
  });

  it('is not where the header\'s Projects link leads', async () => {
    rememberArticle(ARTICLE);
    backendFor(WRITER, { '/projects/p-1/articles/a-1/document': OPENED });
    openApp('/settings/password');
    await screen.findByRole('heading', { name: 'Password' });

    await userEvent.click(screen.getAllByRole('link', { name: 'Projects' })[0] as HTMLElement);

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(address()).toBe('/projects');
  });

  it('leads signed-out people to plain sign-in, and from there to the list', async () => {
    rememberArticle(ARTICLE);
    backendFor(null, { '/auth/sign-in': () => WRITER });
    openApp('/');
    await userEvent.type(await screen.findByLabelText('Sign-in name'), 'writer');
    expect(address()).toBe('/sign-in');
    await userEvent.type(screen.getByLabelText('Password'), 'a long passphrase{Enter}');

    await waitFor(() => expect(address()).toBe('/projects'));
  });

  it('offers the way back to the list on the not-found page of an article, in the editor and the other screens', async () => {
    backendFor(WRITER, { '/projects/p-9/articles/a-9/document': () => refusal(404, 'No such article.'), '/projects/p-9/articles/a-9/revisions': () => refusal(404, 'No such article.') });
    openApp('/projects/p-9/articles/a-9/versions');

    expect(await screen.findByRole('link', { name: 'Go to your projects' })).toHaveAttribute('href', '/projects');
  });
});
