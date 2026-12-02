import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { fakeSaving } from '@/test/claims';

import { LeavingLink, LeavingTextLink } from './LeavingLink';

/** A saving whose send is finished by the test. */
function sending(status: 'saved' | 'unsaved' | 'saving' | 'offline') {
  let finish: () => void = () => undefined;
  const saving = fakeSaving({ status, saveBeforeLeaving: vi.fn(() => new Promise<void>((resolve) => (finish = resolve))) });
  return { saving, finish: () => act(async () => finish()) };
}

describe.each([
  ['the button', (saving: ReturnType<typeof fakeSaving>) => <LeavingLink to="/projects/p-1/sources" variant="secondary" saving={saving}>Add sources</LeavingLink>],
  ['the text link', (saving: ReturnType<typeof fakeSaving>) => <LeavingTextLink to="/projects/p-1/sources" saving={saving}>Add sources</LeavingTextLink>],
])('%s that leaves the editor', (_, show) => {
  it.each(['unsaved', 'saving', 'offline'] as const)('waits for the text to be sent when it is %s, then goes', async (status) => {
    const { saving, finish } = sending(status);
    render(show(saving));

    await userEvent.click(screen.getByRole('link', { name: 'Add sources' }));
    expect(saving.saveBeforeLeaving).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('link', { name: 'Saving…' })).toHaveAttribute('aria-busy', 'true');
    expect(window.location.pathname).not.toBe('/projects/p-1/sources');

    await finish();
    expect(window.location.pathname).toBe('/projects/p-1/sources');
    window.history.replaceState(null, '', '/');
  });

  it('does not pull the writer back when they have gone elsewhere while the text was on its way', async () => {
    const { saving, finish } = sending('unsaved');
    render(show(saving));

    await userEvent.click(screen.getByRole('link', { name: 'Add sources' }));
    act(() => window.history.pushState(null, '', '/settings/model'));
    await finish();

    expect(window.location.pathname).toBe('/settings/model');
    window.history.replaceState(null, '', '/');
  });

  it('goes at once when the text is saved', async () => {
    const { saving } = sending('saved');
    render(show(saving));

    await userEvent.click(screen.getByRole('link', { name: 'Add sources' }));

    expect(saving.saveBeforeLeaving).not.toHaveBeenCalled();
    expect(window.location.pathname).toBe('/projects/p-1/sources');
    window.history.replaceState(null, '', '/');
  });

  it('is left to the browser when it opens in a new tab', async () => {
    const { saving } = sending('unsaved');
    render(show(saving));

    fireEvent.click(screen.getByRole('link', { name: 'Add sources' }), { ctrlKey: true });

    expect(saving.saveBeforeLeaving).not.toHaveBeenCalled();
  });
});
