/** What the editor screen's tests share: one article on a fake server, and the live editor behind the page. */
import { act, screen } from '@testing-library/react';
import type { Editor as TiptapEditor } from '@tiptap/core';
import { vi } from 'vitest';

import type { OpenedDocument } from '@/api/projects';
import { type } from '@/editor/testing';
import { AUTOSAVE_DELAY_MS } from '@/screens/editor/documentSaver';

import { WRITER, backendFor, openApp } from './app';
import type { User } from '@/api/auth';
import type { RecordedRequest } from './backend';
import { article, project, revision } from './projects';

export const OPENED: OpenedDocument = {
  project: project({ id: 'p-1', title: 'Chunk overlap, a first look' }),
  document: article('Chunk overlap', 'Overlap helps.'),
  etag: 'etag-0',
  revision: revision(3),
};

/** The server's answer to a save; the project in it carries the title the server now gives the article. */
export const savedAs = (etag: string, ordinal: number, title = OPENED.project.title) => ({
  etag,
  revision: revision(ordinal),
  saved_at: '2026-03-01T10:05:00Z',
  project: project({ id: 'p-1', title }),
});

export const conflictAnswer = () =>
  new Response(
    JSON.stringify({
      detail: 'The article changed.',
      current_etag: 'etag-elsewhere',
      current_revision: revision(9),
    }),
    { status: 409, headers: { 'content-type': 'application/json' } },
  );

type Routes = Parameters<typeof backendFor>[1];
export type Save = (request: RecordedRequest) => unknown;

/** The server for one article: it opens it as `served`, and answers each save as the test says. */
export function articleBackend(
  save: Save = () => savedAs('etag-1', 4),
  extra: Routes = {},
  served = OPENED,
  user: User = WRITER,
) {
  return backendFor(user, {
    '/projects/p-1/document': (request: RecordedRequest) => (request.method === 'GET' ? served : save(request)),
    '/projects/p-1/sources': [],
    ...extra,
  });
}

export const saves = (backend: ReturnType<typeof articleBackend>) =>
  backend.commands.filter((command) => command.method === 'PUT');

/** The opening, and the look at the stored article that follows a refusal as a conflict. */
export const documentReads = (backend: ReturnType<typeof articleBackend>) =>
  backend.requests.filter((request) => request.method === 'GET' && request.path.endsWith('/document'));

/** The live editor behind the page, so that text is typed the way the editor itself receives it. */
export function liveEditor(): TiptapEditor {
  return (screen.getByRole('textbox', { name: 'Article' }) as HTMLElement & { editor: TiptapEditor }).editor;
}

export const typeText = (value: string) => act(() => type(liveEditor(), value));
export const pause = (ms = AUTOSAVE_DELAY_MS) => act(async () => void vi.advanceTimersByTime(ms));
export const status = () => document.querySelector('[aria-live="polite"]');

export async function openEditor(path = '/projects/p-1/editor') {
  openApp(path);
  await screen.findByRole('textbox', { name: 'Article' });
}
