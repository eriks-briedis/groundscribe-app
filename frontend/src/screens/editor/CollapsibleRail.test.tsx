import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import { stubLayout } from '@/editor/testing';
import { articleBackend, openEditor } from '@/test/editorScreen';
import { heldUploads, source } from '@/test/sources';
import { dragOf } from '@/test/sourcesScreen';

import { RAIL_COLLAPSED_KEY } from './useRailCollapsed';

beforeEach(() => {
  localStorage.clear();
  stubLayout();
});

const rail = () => screen.getByRole('complementary');
const fold = () => screen.getByRole('button', { name: 'Collapse claims and sources' });
const unfold = () => screen.getByRole('button', { name: 'Expand claims and sources' });

describe('folding the left panel in the editor', () => {
  it('folds into a thin strip and opens again, and the article takes the freed width', async () => {
    articleBackend();
    await openEditor();
    expect(within(rail()).getByRole('heading', { name: 'Sources' })).toBeInTheDocument();

    await userEvent.click(fold());

    expect(rail()).toHaveClass('workspace__rail--folded');
    expect(within(rail()).queryByRole('heading', { name: 'Sources' })).not.toBeInTheDocument();
    expect(unfold()).toHaveFocus();
    expect(screen.getByRole('textbox', { name: 'Article' })).toBeInTheDocument();

    await userEvent.click(unfold());
    expect(rail()).not.toHaveClass('workspace__rail--folded');
    expect(fold()).toHaveFocus();
  });

  it('is reached with the keyboard and says whether it is open', async () => {
    articleBackend();
    await openEditor();

    fold().focus();
    expect(fold()).toHaveAttribute('aria-expanded', 'true');
    await userEvent.keyboard('{Enter}');

    expect(unfold()).toHaveAttribute('aria-expanded', 'false');
  });

  it('is remembered for the browser: the next article opens the way it was left', async () => {
    articleBackend();
    await openEditor();
    await userEvent.click(fold());
    expect(localStorage.getItem(RAIL_COLLAPSED_KEY)).toBe('true');
    cleanup();

    articleBackend();
    await openEditor();

    expect(unfold()).toBeInTheDocument();
  });

  it('still takes files dropped on the page while it is folded', async () => {
    const uploads = heldUploads();
    articleBackend(undefined, { '/projects/p-1/sources': uploads.route });
    await openEditor();
    await userEvent.click(fold());

    fireEvent.drop(window, dragOf(new File(['text'], 'eval-run-notes.md')));

    await waitFor(() => expect(uploads.held).toHaveLength(1));
    expect(uploads.held[0]?.name).toBe('eval-run-notes.md');
  });

  it('keeps what needs attention in view while folded', async () => {
    articleBackend(undefined, { '/projects/p-1/sources': [source({ id: 's-1', name: 'notes.md' })] });
    await openEditor();

    await userEvent.click(fold());

    expect(within(rail()).getByRole('region', { name: 'Claims needing attention' })).toBeInTheDocument();
  });
});
