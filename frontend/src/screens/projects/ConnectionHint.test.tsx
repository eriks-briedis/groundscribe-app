import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ADMIN, WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal } from '@/test/backend';
import { connection } from '@/test/connections';

const TEXT = 'Drafting, requested edits and claim checking need a model connection. Writing, sources and export work without one.';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});

afterEach(() => vi.unstubAllGlobals());

function openProjects(saved: ReturnType<typeof connection> | null | (() => Response), user = WRITER) {
  backendFor(user, { '/settings/model-connection': typeof saved === 'function' ? saved : () => ({ connection: saved }) });
  openApp('/projects');
}

describe('the notice about the model connection on the projects screen', () => {
  it('says what needs a model and what does not, to a person who has none, with a way to add one', async () => {
    openProjects(null);

    expect(await screen.findByText(TEXT)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('link', { name: 'Add a model connection' }));

    expect(address()).toBe('/settings/model');
  });

  it('is not in the way: the projects are there beside it', async () => {
    openProjects(null);

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(await screen.findByText(TEXT)).toBeInTheDocument();
    for (const button of screen.getAllByRole('button', { name: 'New project' })) expect(button).toBeEnabled();
  });

  it('goes with "Not now", and stays gone for that person on the next visit', async () => {
    openProjects(null);
    await userEvent.click(await screen.findByRole('button', { name: 'Not now' }));

    expect(screen.queryByText(TEXT)).not.toBeInTheDocument();
    expect(localStorage.getItem('groundscribe:connection-hint:u-writer')).not.toBeNull();
  });

  it('does not come back when the projects screen is opened again', async () => {
    localStorage.setItem('groundscribe:connection-hint:u-writer', 'dismissed');
    openProjects(null);

    await screen.findByRole('heading', { name: 'Projects' });
    await waitFor(() => expect(screen.queryByText(TEXT)).not.toBeInTheDocument());
  });

  it('is remembered for each person on their own', async () => {
    localStorage.setItem('groundscribe:connection-hint:u-writer', 'dismissed');
    openProjects(null, ADMIN);

    expect(await screen.findByText(TEXT)).toBeInTheDocument();
  });

  it('is never shown to a person who has a connection', async () => {
    openProjects(connection());

    await screen.findByRole('heading', { name: 'Projects' });
    await waitFor(() => expect(screen.queryByText(TEXT)).not.toBeInTheDocument());
  });

  it('is not shown while it is unknown whether there is a connection', async () => {
    openProjects(() => refusal(500, 'Broken.'));

    await screen.findByRole('heading', { name: 'Projects' });
    expect(screen.queryByText(TEXT)).not.toBeInTheDocument();
  });

  it('still goes for this visit when the browser will not remember', async () => {
    openProjects(null);
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Not now' }));

    expect(screen.queryByText(TEXT)).not.toBeInTheDocument();
    set.mockRestore();
  });
});
