/** What the Sources screen's tests share: a server for one project's sources, and the screen opened on it. */
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { expect } from 'vitest';

import type { Source } from '@/api/sources';

import { WRITER, backendFor, openApp } from './app';
import { OPENED } from './editorScreen';
import { articleSummary, project } from './projects';

type Routes = Parameters<typeof backendFor>[1];

/** The server for project `p-1`, with its one article `a-1`, and `list` as its sources; `extra` adds or replaces routes. */
export function sourcesBackend(list: Source[] = [], extra: Routes = {}) {
  return backendFor(WRITER, {
    '/projects/p-1': project(),
    '/projects/p-1/articles': { articles: [articleSummary({ title: OPENED.article.title })] },
    '/projects/p-1/articles/a-1/document': OPENED,
    '/projects/p-1/sources': list,
    ...extra,
  });
}

/** The Sources screen, once its heading is there and the list has been read. */
export async function openSources(search = '') {
  openApp(`/projects/p-1/sources${search}`);
  await screen.findByRole('heading', { name: 'Sources', level: 1 });
  await waitFor(() => expect(screen.queryByText('Loading the sources')).not.toBeInTheDocument());
}

/** The list item of the source with this name. */
export function rowOf(name: string): HTMLElement {
  const row = screen.getByText(name, { selector: '.source-row__name' }).closest('li');
  if (!row) throw new Error(`${name} is not in a row`);
  return row;
}

/** A drag of files as the browser describes it. */
export const dragOf = (...files: File[]) => ({ dataTransfer: { types: ['Files'], files } });

/** Files dropped on the large target of the Sources screen. */
export function dropOnTarget(...files: File[]) {
  const target = screen.getByText('Drop files here').closest('.drop-zone');
  if (!target) throw new Error('no drop target');
  fireEvent.drop(target, dragOf(...files));
}

/** The hidden file input behind a button, found through the button's own row or region. */
export function pickerIn(region: HTMLElement): HTMLInputElement {
  const input = region.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error('no file picker here');
  return input;
}

export const inList = () => within(screen.getByRole('list', { name: 'Sources' }));

/** Opens the "More actions" menu of the source with this name and chooses an item of it. */
export async function chooseFromMenu(name: string, item: string) {
  await userEvent.click(await screen.findByRole('button', { name: `More actions for ${name}` }));
  await userEvent.click(within(screen.getByRole('menu', { name: `More actions for ${name}` })).getByRole('menuitem', { name: item }));
}
