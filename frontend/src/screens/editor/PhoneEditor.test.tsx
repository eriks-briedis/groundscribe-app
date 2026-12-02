import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { stubLayout } from '@/editor/testing';
import { articleBackend, openEditor } from '@/test/editorScreen';
import { source } from '@/test/sources';
import { stubWindowWidth } from '@/test/windowWidth';

beforeEach(() => {
  localStorage.clear();
  stubLayout();
});

afterEach(() => vi.unstubAllGlobals());

const header = () => within(screen.getAllByRole('banner')[0] as HTMLElement);
const more = () => screen.getByRole('button', { name: 'More' });
const toolbar = () => within(screen.getByRole('toolbar', { name: 'Formatting' }));

async function openOnPhone(width = 390) {
  stubWindowWidth(width);
  articleBackend(undefined, { '/projects/p-1/sources': [source({ id: 's-1', name: 'eval-run-notes.md' })] });
  await openEditor();
}

describe('the editor on a phone', () => {
  it('has one header row: the mark, the title, the saving indicator and the menu', async () => {
    await openOnPhone();

    // The title is the control that renames the article.
    expect(header().getByRole('button', { name: 'Chunk overlap, a first look' })).toHaveAttribute('title', 'Rename article');
    expect(header().getAllByRole('button').map((button) => button.getAttribute('aria-label') ?? button.textContent)).toEqual([
      'Chunk overlap, a first look',
      'Saved, revision 3',
      'More',
    ]);
    expect(header().queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument();
    expect(header().queryByRole('link', { name: 'Export' })).not.toBeInTheDocument();
  });

  it('has undo and redo in the formatting toolbar, and a named button for comments', async () => {
    await openOnPhone();

    expect(toolbar().getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    expect(toolbar().getByRole('button', { name: 'Redo' })).toBeInTheDocument();
    expect(toolbar().getByRole('button', { name: 'Comment on selection' })).toBeInTheDocument();
  });

  it('has no rail, since its content is in the menu', async () => {
    await openOnPhone();

    expect(screen.queryByRole('complementary')).not.toBeInTheDocument();
  });

  it('puts the articles, the sources, the comments, the claims and the review in the menu, with the counts', async () => {
    await openOnPhone();

    await userEvent.click(more());

    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual([
      'Articles',
      'Sources',
      'Editor',
      'Draft',
      'Versions',
      'Export',
      'Model calls',
      'Chunk overlap, a first look',
      'New article',
      'Add sources',
      'Paste text',
      'Comments · 0',
      'Claims and sources',
      'Review · 0',
      'Review article',
      'Settings',
    ]);
    expect(screen.getByRole('menuitem', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
  });

  it('opens the claims and sources as a sheet, and gives the focus back to the menu button when it closes', async () => {
    await openOnPhone();
    await userEvent.click(more());

    await userEvent.click(screen.getByRole('menuitem', { name: 'Claims and sources' }));

    const sheet = screen.getByRole('dialog', { name: 'Claims and sources' });
    expect(within(sheet).getByRole('heading', { name: 'Factual claims' })).toBeInTheDocument();
    expect(within(sheet).getByRole('link', { name: 'eval-run-notes.md' })).toBeInTheDocument();
    expect(within(sheet).getByRole('button', { name: 'Check now' })).toBeInTheDocument();

    await userEvent.click(within(sheet).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(more()).toHaveFocus();
  });

  it('opens the comments as a sheet, the same dialog narrow windows use, and returns the focus on Escape', async () => {
    await openOnPhone();
    await userEvent.click(more());

    await userEvent.click(screen.getByRole('menuitem', { name: 'Comments · 0' }));

    expect(screen.getByRole('dialog', { name: 'Comments' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(more()).toHaveFocus();
  });

  it('opens the file picker for Add sources, and the paste dialog for Paste text', async () => {
    await openOnPhone();
    const click = vi.spyOn(HTMLInputElement.prototype, 'click');
    await userEvent.click(more());

    await userEvent.click(screen.getByRole('menuitem', { name: 'Add sources' }));
    expect(click).toHaveBeenCalledTimes(1);

    await userEvent.click(more());
    await userEvent.click(screen.getByRole('menuitem', { name: 'Paste text' }));
    expect(screen.getByRole('dialog', { name: 'Paste text' })).toBeInTheDocument();
  });

  it('moves to another page from the menu', async () => {
    await openOnPhone();
    await userEvent.click(more());

    await userEvent.click(screen.getByRole('menuitem', { name: 'Export' }));

    expect(window.location.pathname).toBe('/projects/p-1/articles/a-1/export');
  });
});

describe('the editor on a tablet', () => {
  it('keeps the rail, which can be folded, and the tabs, with comments a button away', async () => {
    await openOnPhone(900);

    expect(screen.getByRole('complementary')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Collapse claims and sources' })).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Project' })).toBeInTheDocument();
    expect(header().getByRole('button', { name: 'Comments · 0' })).toBeInTheDocument();
    expect(header().queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument();
    expect(toolbar().getByRole('button', { name: 'Undo' })).toBeInTheDocument();
  });
});

describe('the editor on a wide window', () => {
  it('keeps undo and redo in the header, and not in the toolbar', async () => {
    stubWindowWidth(1440);
    articleBackend();
    await openEditor();

    expect(header().getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    expect(toolbar().queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument();
    expect(header().getByRole('link', { name: 'Export' })).toBeInTheDocument();
  });
});
